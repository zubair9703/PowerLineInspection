---
name: inspection-input-ingestion
description: Handle inspection folder ingestion from S3, normalize inspection IDs using tower identifier, voltage capacity and site name, validate the expected media hierarchy, manage local input storage, and route media to the appropriate detection models.
---

# Inspection Input Ingestion

## Objective

Implement a consistent backend input contract that accepts an S3 folder path, normalizes the inspection ID, downloads and stores the inspection dataset locally, validates its structure, and routes media to the appropriate detection models.

## 1. Input Contract

The backend accepts an S3 folder path pointing to an inspection dataset.

Example:

```text
s3://inspection-bucket/inspection-001/
```

Expected folder hierarchy:

```text
inspection-001/
│
├── Video/
│   ├── video_001.mp4
│   └── video_002.mp4
│
├── Tower_image/
│   ├── RGB/
│   │   ├── tower_001.jpg
│   │   └── tower_002.jpg
│   │
│   └── Thermal/
│       └── thermal_001.jpg
│
└── Images/
    ├── RGB/
    │   ├── image_001.jpg
    │   └── image_002.jpg
    │
    └── Thermal/
        └── thermal_001.jpg
```

Folder names and hierarchy must be validated against the input contract.

Do not silently reinterpret or rename input directories.

## 2. Inspection ID Normalisation

Every inspection must have a normalized, human-readable inspection ID based on tower identifier, voltage capacity and site name.

### Standard Format

```text
{TOWER_IDENTIFIER}-{VOLTAGE_CAPACITY}-{SITE_NAME}
```

Example:

```text
TO1-400KV-SB
```

Components:

- `TO1`: Tower identifier.
- `400KV`: Tower voltage capacity.
- `SB`: Site name.

### Normalisation Rules

- Convert all components to uppercase.
- Remove leading and trailing whitespace.
- Replace spaces and unsupported separators within individual components with the agreed standard separator.
- Use hyphens to separate the three components.
- Normalize voltage capacity to a consistent `KV` representation.
- Validate that all three components are available.
- Do not invent missing tower identifiers, voltage capacities or site names.
- Reject invalid or incomplete inspection identification data with a meaningful validation error.
- Ensure the normalized inspection ID is consistent across database records, local storage and Temporal workflow identification.

### Example

| Input | Normalized |
|---|---|
| to1 / 400kv / sb | TO1-400KV-SB |
| TO1 / 400KV / SB | TO1-400KV-SB |
| to1 / 400KV / sb | TO1-400KV-SB |

Use the normalized ID for local input storage:

```text
input/
└── TO1-400KV-SB/
    ├── Video/
    ├── Tower_image/
    └── Images/
```

Use the normalized inspection ID as the business identifier. If UUIDs are used internally as database primary keys, retain them separately.

Ensure duplicate inspection IDs are handled explicitly rather than silently overwriting existing inspection data.

## 3. API Responsibilities

The API should:

1. Accept the S3 folder path.
2. Obtain or identify the tower identifier, voltage capacity and site name from the agreed inspection metadata source.
3. Normalize and validate the inspection ID.
4. Check whether the inspection already exists.
5. Initiate the inspection processing workflow.
6. Return the inspection identifier and processing status.

Do not download large datasets or execute model inference directly inside the FastAPI request handler.

Use Temporal activities for long-running ingestion and processing operations.

## 4. Local Input Storage

All downloaded inspection datasets must be stored under a dedicated local input directory.

Expected structure:

```text
input/
└── TO1-400KV-SB/
    ├── Video/
    ├── Tower_image/
    │   ├── RGB/
    │   └── Thermal/
    └── Images/
        ├── RGB/
        └── Thermal/
```

### Local Folder Validation

Before downloading:

1. Check whether the inspection folder exists locally.
2. Verify that the existing folder belongs to the requested S3 input.
3. Check whether the expected directory structure and files are present.
4. Reuse the existing dataset if it is complete and valid.
5. Download the dataset if it does not exist or is incomplete.

Do not assume that folder existence alone means the download completed successfully.

Use a completion marker or equivalent validation mechanism to identify complete downloads.

Downloads should be safe to retry and should not leave partially downloaded data appearing as complete.

Avoid unnecessary duplicate downloads.

## 5. Media Routing Contract

The input dataset must be routed according to the following rules.

### Tower and Phase Detection

Input sources:

```text
Video/
Tower_image/RGB/
```

Models:

- Tower detection model
- Phase detection model

Rules:

- Process all supported videos in the Video directory.
- Process RGB images from Tower_image/RGB.
- Thermal tower images must not be passed to these models.
- Maintain the association between source media and inference results.

### Component Detection

Input source:

```text
Images/RGB/
```

Model:

- Component detection model

Rules:

- Process RGB images only.
- Do not pass Images/Thermal to the component detection model.
- Preserve the original image reference for every detection result.

### Thermal Media

Input sources:

```text
Tower_image/Thermal/
Images/Thermal/
```

Rules:

- Accept and preserve thermal media.
- Maintain their association with the inspection.
- Do not perform thermal inference unless explicitly requested and supported by a configured model.
- Do not discard thermal data during ingestion.

## 6. Processing and Routing Flow

```text
API Request
    |
    v
Receive S3 Folder Path
    |
    v
Obtain Inspection Metadata
    |
    v
Normalize Inspection ID
    |
    v
Check Local Input Folder
    |
    +---- Complete and Valid?
    |          |
    |          +---- Yes: Reuse Local Dataset
    |          |
    |          +---- No: Download from S3
    |
    v
Validate Folder Hierarchy
    |
    v
Identify Media Categories
    |
    +-----------------------------+
    |                             |
    v                             v
Video + Tower RGB             Images RGB
    |                             |
    v                             v
Tower Detection              Component Detection
    |
    v
Phase Detection

Thermal Media
    |
    v
Preserve for Future Processing
```

The actual model execution and orchestration must be handled through the existing Temporal workflows and activities.

## 7. Validation Rules

Validate:

- S3 path format and accessibility.
- Inspection ID components and normalized format.
- Expected folder hierarchy.
- Media file availability.
- Supported media formats.
- Download completeness.
- Local folder consistency.
- Duplicate inspection IDs.
- Empty or missing required input directories.

Do not silently skip missing required directories.

Return meaningful validation errors identifying the affected directory, file or inspection metadata.

Thermal directories may be empty if no thermal media is supplied. Do not require thermal files for RGB inference.

## 8. Architectural Rules

- FastAPI handles input requests and workflow initiation.
- S3 operations belong in appropriate activities/services.
- Inspection ID normalization must be implemented as reusable domain logic.
- Local input management must be separate from API routes.
- Use the existing Database Model → Repository → Service pattern for persistence.
- Temporal workflows orchestrate ingestion and downstream processing.
- Activities perform downloading, validation and media preparation.
- Inspection modules handle model-specific inference.
- Do not duplicate S3 download or media routing logic across workflows.
- Preserve inspection and media identifiers throughout processing.

## 9. Code Quality

- Follow the existing repository architecture.
- Reuse existing S3 clients, configuration and storage utilities.
- Avoid unnecessary classes, functions, wrappers and abstractions.
- Keep ingestion, normalization and model routing logic straightforward.
- Use meaningful names and explicit types.
- Handle failures and retries safely.
- Do not hardcode S3 credentials, local paths or bucket names.
- Do not introduce additional infrastructure without a clear requirement.
- Keep code clean, readable and maintainable.
- Do not use emojis in code, logs, comments or documentation.

## 10. Expected Result

A validated, locally available inspection dataset with:

1. Normalized inspection ID using tower identifier, voltage capacity and site name.
2. Original S3 folder hierarchy preserved.
3. Reliable local folder existence and completeness checks.
4. RGB video and tower images routed to tower and phase detection.
5. RGB component images routed to component detection.
6. Thermal media preserved but excluded from current inference.
7. Integration with existing Temporal workflows and activities.

The implementation must integrate with the existing FastAPI, Database, Activities, Workflows and Worker architecture without introducing a parallel processing system.
