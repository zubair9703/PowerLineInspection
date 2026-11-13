# Earth-peak knowledge pack

Seven whole-tower images show eight earth-peak locations using plain yellow points. Short descriptions explain the peak arrangement, viewing angle, and background visibility.

- [ontology.json](ontology.json): the `earth_peak` class, its definition, and visual recognition guidance.
- [reference-gallery.png](reference-gallery.png): whole-tower images and scenario descriptions, with unlabeled point markers.
- [context.json](context.json): anonymous gallery slots, scenario descriptions, image bounds within the gallery, and point coordinates in gallery pixels.
- [new-classes.json](new-classes.json): an empty list, matching the component pack structure.

Single-apex towers have one marked location; the twin-peak example has two. Dense vegetation, ground texture, overlapping wires, and camera angle can affect visibility. The markers describe location, not equipment condition.

All coordinates in `context.json` refer to `reference-gallery.png`, with the origin at the upper-left corner. Points are not object bounding boxes. Class ID 0 belongs to the standalone earth-peak ontology; the COCO and YOLO IDs reserve class mappings rather than providing a training export.
