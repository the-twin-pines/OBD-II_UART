"""Check the inherited SparkFun EAGLE schematic, board, and v13 panel offline."""

from collections import Counter, defaultdict
from decimal import Decimal
from hashlib import sha256
from pathlib import Path
import sys
import xml.etree.ElementTree as ET


ROOT = Path(__file__).resolve().parents[1]
SCHEMATIC = "Hardware/OBD-II-UART.sch"
BOARD = "Hardware/OBD-II-UART.brd"
PANEL = "Production/OBD-II-UART_Panel_v13.brd"
ZERO = Decimal(0)


def require(condition, message):
    if not condition:
        raise ValueError(message)


def read_design(path, kind):
    data = (ROOT / path).read_bytes()
    eagle = ET.fromstring(data)
    design = eagle.find(f"drawing/{kind}")
    require(eagle.tag == "eagle" and design is not None, f"{path} has no EAGLE {kind}")
    print(f"{path}  EAGLE {eagle.attrib['version']}  SHA-256 {sha256(data).hexdigest()}")
    return design


def indexed(records, key, description):
    result = {}
    for record in records:
        index = key(record)
        require(index not in result, f"duplicate {description} {index}")
        result[index] = record
    return result


def named(records, description):
    return indexed(records, lambda element: element.attrib["name"], description)


def packages(design):
    return {
        (library.attrib["name"], package.attrib["name"]): package
        for library in design.findall("libraries/library")
        for package in library.findall("packages/package")
    }


def footprint(element):
    return element.attrib["library"], element.attrib["package"]


def contact_sets(board):
    elements = named(board.findall("elements/element"), "element")
    pads = {
        key: {node.attrib["name"] for node in package if node.tag in ("pad", "smd")}
        for key, package in packages(board).items()
    }
    signals = {}
    assigned = set()
    for signal in board.findall("signals/signal"):
        name = signal.attrib["name"]
        require(name not in signals, f"duplicate signal {name}")
        contacts = set()
        for contact in signal.findall("contactref"):
            element, pad = contact.attrib["element"], contact.attrib["pad"]
            target = element, pad
            require(element in elements and pad in pads[footprint(elements[element])],
                    f"signal {name} references absent pad {element}/{pad}")
            require(target not in assigned, f"pad {element}/{pad} has multiple signal references")
            contacts.add(target)
            assigned.add(target)
        require(contacts, f"signal {name} has no endpoint")
        signals[name] = frozenset(contacts)
    return elements, signals


def schematic_contacts(schematic, elements, board_packages):
    devices = {
        (library.attrib["name"], deviceset.attrib["name"], dev.attrib["name"]): dev
        for library in schematic.findall("libraries/library")
        for deviceset in library.findall("devicesets/deviceset")
        for dev in deviceset.findall("devices/device")
    }
    pin_maps = {}
    part_kinds = Counter()
    parts = named(schematic.findall("parts/part"), "schematic part")
    for part in parts.values():
        name = part.attrib["name"]
        library, deviceset, device = (part.attrib[k] for k in ("library", "deviceset", "device"))
        definition = devices[library, deviceset, device]
        package = definition.get("package")
        if not package:
            require(name not in elements, f"schematic-only part {name} has a board element")
            part_kinds[library, deviceset] += 1
            continue
        key = library, package
        require(name in elements and footprint(elements[name]) == key,
                f"part {name} does not match the board's library and package")
        pads = {node.attrib["name"] for node in board_packages[key] if node.tag in ("pad", "smd")}
        connects = indexed(
            definition.findall("connects/connect"),
            lambda c: (c.attrib["gate"], c.attrib["pin"]),
            f"package pin for {name}",
        )
        pin_maps[name] = {pin: tuple(c.attrib["pad"].split()) for pin, c in connects.items()}
        for pin, lands in pin_maps[name].items():
            require(lands and set(lands) <= pads, f"part {name} pin {pin} references absent package pads")
    require(pin_maps.keys() == elements.keys(), "some board elements lack schematic counterparts")

    nets = defaultdict(set)
    sheets = schematic.findall("sheets/sheet")
    for sheet in sheets:
        for net in sheet.findall("nets/net"):
            for ref in net.findall("segment/pinref"):
                part = ref.attrib["part"]
                require(part in parts, f"pin reference names absent part {part}")
                if part not in pin_maps:
                    continue
                pin = ref.attrib["gate"], ref.attrib["pin"]
                require(pin in pin_maps[part], f"net {net.attrib['name']} has unmapped {part} pin {pin}")
                nets[net.attrib["name"]].update((part, pad) for pad in pin_maps[part][pin])
    print(f"schematic  {len(sheets)} sheets  {len(pin_maps)} placed parts  {sum(part_kinds.values())} parts without packages")
    print("schematic-only device sets  " + ", ".join(
        f"{library}/{device}={count}" for (library, device), count in sorted(part_kinds.items())
    ))
    return {name: frozenset(ends) for name, ends in nets.items()}


def xml_record(element, dx=ZERO, dy=ZERO):
    attrs = {}
    for name, value in element.attrib.items():
        if name in ("x", "x1", "x2"):
            attrs[name] = Decimal(value) - dx
        elif name in ("y", "y1", "y2"):
            attrs[name] = Decimal(value) - dy
        else:
            attrs[name] = value
    return (element.tag, tuple(sorted(attrs.items())), (element.text or "").strip(),
            tuple(xml_record(child, dx, dy) for child in element))


def dim_edges(design, dx=ZERO, dy=ZERO):
    return Counter(xml_record(wire, dx, dy) for wire in design.findall("plain/wire")
                   if wire.attrib["layer"] == "20")


def placement(element, dx=ZERO, dy=ZERO):
    attrs = element.attrib
    return (*footprint(element), attrs["value"], attrs.get("rot", "R0"),
            Decimal(attrs["x"]) + dx, Decimal(attrs["y"]) + dy)


def panel_tiles(board, panel, single_elements, single_signals):
    panel_elements, panel_contacts = contact_sets(panel)
    board_packages = packages(board)
    panel_packages = packages(panel)
    reference_only = ("SparkFun", "CREATIVE_COMMONS")
    shared_elements = {name: element for name, element in single_elements.items()
                       if footprint(element) != reference_only}
    excluded = single_elements.keys() - shared_elements.keys()
    require(len(excluded) == 1, "expected a single off-board Creative Commons artwork element")
    for key in {footprint(element) for element in shared_elements.values()}:
        require(key in panel_packages and xml_record(board_packages[key]) == xml_record(panel_packages[key]),
                f"panel footprint definition differs for {key}")

    base_outline = dim_edges(board)
    require(sum(base_outline.values()) == 4, "expected four single-board outline edges")
    panel_outline = dim_edges(panel)
    def left_to_right_dimension_wires(design):
        return [
            wire for wire in design.findall("plain/wire")
            if wire.attrib["layer"] == "20"
            and Decimal(wire.attrib["y1"]) == Decimal(wire.attrib["y2"])
            and Decimal(wire.attrib["x1"]) < Decimal(wire.attrib["x2"])
        ]

    lower, = left_to_right_dimension_wires(board)
    origin_x, origin_y = Decimal(lower.attrib["x1"]), Decimal(lower.attrib["y1"])
    width = Decimal(lower.attrib["x2"]) - origin_x
    candidates = {
        (Decimal(w.attrib["x1"]) - origin_x, Decimal(w.attrib["y1"]) - origin_y)
        for w in left_to_right_dimension_wires(panel)
        if Decimal(w.attrib["x2"]) - Decimal(w.attrib["x1"]) == width
    }
    tiles = [(dx, dy) for dx, dy in sorted(candidates, key=lambda pos: pos[::-1])
             if not (dim_edges(board, -dx, -dy) - panel_outline)]
    require(len(tiles) == 10, f"expected ten translated outlines, found {len(tiles)}")

    by_location = indexed(panel_elements.values(), placement, "panel footprint placement")
    by_contacts = indexed(panel_contacts, panel_contacts.__getitem__, "panel signal endpoint set")
    panel_signals = named(panel.findall("signals/signal"), "panel signal")
    board_signals = named(board.findall("signals/signal"), "board signal")
    used_placements, used_signals = set(), set()
    mapped_outlines = Counter()
    for number, (dx, dy) in enumerate(tiles, 1):
        mapped_outlines.update(dim_edges(board, -dx, -dy))
        names = {}
        for name, element in shared_elements.items():
            location = placement(element, dx, dy)
            require(location in by_location, f"tile {number} is missing placement {name} at {location[-2:]}")
            panel_name = by_location[location].attrib["name"]
            require(panel_name not in used_placements, f"panel placement {panel_name} occurs in two tiles")
            used_placements.add(panel_name)
            names[name] = panel_name

        counts = Counter()
        for signal, endpoints in single_signals.items():
            require(all(element in names for element, _ in endpoints),
                    f"signal {signal} touches the excluded artwork element")
            translated = frozenset((names[element], pad) for element, pad in endpoints)
            require(translated in by_contacts, f"tile {number} has no endpoint match for {signal}")
            panel_name = by_contacts[translated]
            require(panel_name not in used_signals, f"panel signal {panel_name} matches two board signals")
            used_signals.add(panel_name)

            source = [node for node in board_signals[signal] if node.tag != "contactref"]
            derived = [node for node in panel_signals[panel_name] if node.tag != "contactref"]
            require(Counter(map(xml_record, source)) ==
                    Counter(xml_record(node, dx, dy) for node in derived),
                    f"tile {number} stored signal geometry differs for {signal}/{panel_name}")
            counts.update(node.tag for node in source)

        print(f"tile {number:2}  offset ({dx}, {dy}) mm  {len(names)} placements  "
              f"{len(single_signals)} endpoint sets  {counts['wire']} wires  {counts['via']} vias  "
              f"{counts['polygon']} polygons")

    require(not (mapped_outlines - panel_outline), "some panel outline segments were counted twice")
    require(used_signals == panel_contacts.keys(), "panel has unmatched signals")
    leftovers = panel_elements.keys() - used_placements
    rail_parts = Counter(footprint(panel_elements[name]) for name in leftovers)
    require(rail_parts == {("SparkFun-Aesthetics", "FIDUCIAL-1X2"): 2,
                           ("SparkFun-Retired", "FIDUCIAL-1.5X3"): 1},
            f"unexpected panel-only footprint inventory {dict(rail_parts)}")
    rail_segments = sum((panel_outline - mapped_outlines).values())
    require(rail_segments == 24, f"expected 24 extra layer-20 edges, found {rail_segments}")
    print("panel-only elements  " + ", ".join(
        f"{name} ({'/'.join(footprint(panel_elements[name]))})" for name in sorted(leftovers)
    ))
    print(f"panel-only layer-20 segments  {rail_segments}")
    print(f"board-only artwork  {next(iter(excluded))} (CREATIVE_COMMONS)")


def main():
    try:
        schematic = read_design(SCHEMATIC, "schematic")
        board = read_design(BOARD, "board")
        panel = read_design(PANEL, "board")
        elements, contacts = contact_sets(board)
        expected = schematic_contacts(schematic, elements, packages(board))
        for name in sorted(expected.keys() | contacts.keys()):
            require(expected.get(name) == contacts.get(name),
                    f"schematic and board endpoints differ for {name}")
        print(f"schematic / board  {len(contacts)} named net endpoint sets  "
              f"{sum(map(len, contacts.values()))} contacts")
        panel_tiles(board, panel, elements, contacts)
    except (OSError, ET.ParseError, KeyError, ValueError) as err:
        print(f"EAGLE reference check failed. {err}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
