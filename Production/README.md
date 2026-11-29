# EAGLE v13 panel

[SparkFun's original PCB and schematic](../Hardware) are EAGLE 6.4 files. The
[production panel](OBD-II-UART_Panel_v13.brd) is an EAGLE 7.4.0 file.
The original design and the drawing-derived references retain SparkFun's
attribution and [CC BY-SA 3.0 license](https://creativecommons.org/licenses/by-sa/3.0/).

Run `python3 Production/check-eagle-references.py` from the repository root.
It reads the three XML files and prints their hashes, version numbers, and
comparison results. It needs only Python's standard library.

## Schematic and board

The four sheets contain 88 parts with PCB packages and 111 schematic-only
parts. The latter comprise sheet frames, supply symbols, and ports. Following
each schematic part's library, device, gate, and pin to its pad or pads and
combining named nets across sheets yields 62 board signal endpoint sets and
228 contacts. Every endpoint set agrees with the corresponding board signal.
PCB placements include the two entries marked `DNP`.

## Panel

The checker locates ten copies of the single-board layer-20 outline by exact
translation in the EAGLE drawing's millimetre coordinates. The x offsets are
0 and 69.088. The y offsets are 0, 53.34, 106.68, 160.02, and 213.36.

Each copy agrees with 87 of the 88 single-board element records in footprint
name, footprint definition, value, position, and rotation. The source's
off-board `U$1` Creative Commons artwork is absent from every copy. The
other three panel elements are tooling fiducials `E$1`, `E$5`, and `E$8`.
The layer-20 inventory has 40 edges from board outlines and 24 further rail
segments. The checker reports these categories separately.

EAGLE renames individual components and signals during panelization. The checker
recovers the component correspondence from each translated tile geometry, then
pairs signals by their remapped endpoint sets. In every copy, all 62 sets match,
as do the stored 739 wires, 100 vias, and six polygons after reversing the
coordinate translation. The comparison uses exact decimal coordinates and
ignores XML attribute order and the ordering of sibling signal primitives.

This is an offline comparison of stored XML. Copper pour computation, rendered
solder mask, rule checking, assembly, and fabrication remain separate checks.
