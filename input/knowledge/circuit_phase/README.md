# Circuit and phase knowledge pack

15 drone views show 29 circuit groups and 87 phase locations. Views with one, two, and three circuit groups share one ontology and one gallery across all tower capacities. Each image retains its full field of view and has a short scenario description.

- [ontology.json](ontology.json): the Circuit class, visual recognition rules, and R, Y, B definitions in its phase_keypoints section.
- [reference-gallery.png](reference-gallery.png): cyan circuit outlines with plain phase points. Red = R, yellow = Y, blue = B.
- [context.json](context.json): anonymous gallery slots, circuit boxes, phase points, and scenario descriptions.
- [new-classes.json](new-classes.json): an empty list matching the component pack structure.

Circuit is one object class; its three phase points are not separate detector-box classes. A three-circuit configuration contains three distinct circuit instances and nine phase locations. Preserve each circuit's three-point set even when outlines overlap. Keep the R, Y, B order within each circuit. A triangular arrangement can distribute phases across the mast, while an oblique view can shift or overlap vertical groups. Do not infer phase identity by sorting image height.

All geometry in context.json uses pixels in reference-gallery.png, with the origin at the upper-left corner. The gallery includes only selected visible groups; their count is not a claim about the tower's total circuits. Phase colors identify reference roles rather than hardware colors, electrical sequence measurements, or condition. Class mappings are defined for compatibility; this pack is not a training export.
