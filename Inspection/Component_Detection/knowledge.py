"""The backend's own knowledge about powerline components.

A knowledge folder holds the ontology (the classes that can be detected), the reference
galleries that show the vision model what each class looks like, and any classes added
later with their example pictures. It is loaded as it was shipped and never supplied by
the caller of the pipeline.
"""

import json
from pathlib import Path

KNOWLEDGE_FILES = ("ontology.json", "context.json", "new-classes.json")


def read_knowledge(folder):
    """{"folder", "ontology", "references", "new_classes"} from a ready-built folder.

    Raises ValueError when the folder is incomplete or its ontology is unusable. The
    folder is incomplete, too, when a picture it names is not in it: its reference
    galleries, or the example of a class added later.
    """
    folder = Path(folder)
    missing = [name for name in KNOWLEDGE_FILES if not (folder / name).is_file()]
    if missing:
        raise ValueError(f"the knowledge folder {folder} is missing {', '.join(missing)}")

    ontology, references, new_classes = (
        json.loads((folder / name).read_text(encoding="utf-8")) for name in KNOWLEDGE_FILES)
    class_ids = [component["id"] for component in ontology["classes"]]
    if not class_ids or len(set(class_ids)) != len(class_ids):
        raise ValueError("the ontology needs at least one class and no repeated class id")

    pictures = [references.get("gallery_path"), (references.get("focus") or {}).get("gallery_path")]
    pictures += [example for new_class in new_classes for example in new_class["images"]]
    missing = [name for name in pictures if name and not (folder / name).is_file()]
    if missing:
        raise ValueError(f"the knowledge folder {folder} is missing {', '.join(missing)}")
    return {"folder": folder, "ontology": ontology, "references": references,
            "new_classes": new_classes}


def class_names(ontology):
    """{class id: canonical class name}."""
    return {component["id"]: component["name"] for component in ontology["classes"]}


def class_ids_by_name(ontology):
    """{class name or alias: class id}, for matching a detector's own class names."""
    return {name: component["id"]
            for component in ontology["classes"]
            for name in [component["name"], *component.get("aliases", [])]}
