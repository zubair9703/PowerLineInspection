# CLAUDE.md

## Project Overview

Local ML inference system for drone image/video inspection.

The system uses FastAPI, Temporal, PostgreSQL, SQLAlchemy, MinIO, and Docker. ML inference is executed through Temporal workers.

## Repository Structure

```text
project/
│
├── Server/
│   ├── API routes
│   └── API-specific dependencies
│
├── Database/
│   ├── Models/
│   ├── Repositories/
│   ├── Services/
│   ├── session.py
│   └── base.py
│
├── Inspection/
│   ├── Model/
│   ├── Inferencing/
│   ├── Geolocation_Meta_Data_Extraction/
│   └── Detection_Visualisation/
│
├── Activities/
│   └── Temporal activities
│
├── Workflows/
│   └── Temporal workflows
│
├── Worker/
│   └── Temporal worker configuration and startup
│
├── Deployment/
│   └── Local deployment configuration
│
├── Docker_Sanity/
│   └── Docker/environment sanity checks
│
├── Migration/
│   └── Alembic database migrations
│
└── main.py
```

## Responsibilities

### Server

Responsible only for the API layer.

- FastAPI routes
- Request/response handling
- API validation
- API dependencies

Do not place database models, repositories, or database services inside `Server`.

### Database

Use SQLAlchemy with the:

```text
Model → Repository → Service
```

pattern.

```text
Database/
├── Models/
├── Repositories/
└── Services/
```

#### Models

Define SQLAlchemy ORM models, fields, relationships, and database structure.

#### Repositories

Handle database queries and persistence using SQLAlchemy.

Repositories should encapsulate database access so that API routes and activities do not contain complex SQLAlchemy queries.

#### Services

Contain database-related business operations and coordinate repositories.

Services should use repositories rather than directly embedding database queries.

Do not bypass the Model → Repository → Service structure without a clear reason.

### Inspection

Contains ML and inspection-domain functionality.

- `Model/` — model loading and model definitions
- `Inferencing/` — preprocessing and inference
- `Geolocation_Meta_Data_Extraction/` — GPS/geospatial metadata extraction
- `Detection_Visualisation/` — detection annotations and visualisation

Inspection code should remain independent of FastAPI and Temporal.

### Activities

Contains Temporal activities that perform actual work.

Examples:

- Media preparation
- Geolocation metadata extraction
- ML inference
- Detection visualisation
- Database persistence

Activities should use the appropriate Inspection or Database services rather than duplicating their logic.

### Workflows

Contains Temporal workflows and orchestration logic.

Workflows define:

- Activity execution order
- Timeouts
- Retries
- Workflow state

Workflows must be deterministic.

Do not perform direct file I/O, database operations, ML inference, or external API calls inside workflows.

### Worker

Contains Temporal worker configuration and startup.

Workers register workflows and activities and connect them to the appropriate task queues.

### Deployment

Contains local Docker Compose and deployment configuration for:

- FastAPI
- Temporal
- Temporal UI
- PostgreSQL
- MinIO
- ML/Temporal worker

### Docker_Sanity

Contains scripts/checks for validating the local Docker environment, including GPU availability where required.

### Migration

Contains Alembic migrations for PostgreSQL schema changes.

Database model changes must have the corresponding migration.

### main.py

Application entry point.

Keep `main.py` lightweight. It should initialize and start the application only.

## Architecture

```text
Client
   |
   v
Server / FastAPI
   |
   +----------------+
   |                |
   v                v
Database         Temporal
   |                |
   |                v
   |            Workflows
   |                |
   |                v
   |            Activities
   |                |
   |         +------+------+
   |         |             |
   |         v             v
   |    Inspection     Database
   |         |          Service
   |         v             |
   |    ML Inference       |
   |                       |
   +----------+------------+
              |
              v
          PostgreSQL

MinIO stores images, videos, and generated artifacts.
```

## Database Coding Rule

Always follow:

```text
Model
  ↓
Repository
  ↓
Service
```

Example:

```python
# Route
inspection_service.create_inspection(...)

# Service
repository.create(...)

# Repository
session.add(Inspection(...))
```

Avoid:

```python
# Route directly querying SQLAlchemy
session.query(Inspection).filter(...)

# Activity containing complex database queries
```

## Code Quality and Simplicity

Write code that is:

- Human-readable
- Neat
- Clean
- Simple
- Easy to maintain
- Easy for another developer to understand

Do not over-engineer the code.

### Avoid unnecessary abstractions

Do not create classes, functions, interfaces, wrappers, factories, managers, or utility modules unless they provide a real benefit.

Prefer a simple function when a class is not required.

Prefer direct, readable code over excessive abstraction.

Do not create a function merely to wrap one obvious line of code unless it improves readability or provides meaningful reuse.

Do not introduce design patterns just for the sake of using a design pattern.

### Keep responsibilities clear

Each class/function should have a clear purpose.

Avoid:

- God classes
- Very large functions
- Deeply nested abstractions
- Duplicate logic
- Unnecessary helper layers
- Premature generic frameworks

Use meaningful names and straightforward control flow.

### Before adding code

First check whether existing functionality can be reused.

Do not create a new class or function when an existing one already provides the required behavior.

Keep the implementation as small as reasonably possible while maintaining clean architecture.

## General Rules

1. FastAPI handles API concerns.
2. Database is a top-level module.
3. SQLAlchemy follows Model → Repository → Service.
4. Temporal handles orchestration.
5. Activities perform executable work.
6. Inspection contains ML/domain logic.
7. Workflows must remain deterministic.
8. PostgreSQL stores metadata/results.
9. MinIO stores large media and generated artifacts.
10. Use environment variables for configuration.
11. Avoid unnecessary classes, functions, abstractions, and dependencies.
12. Prefer readable and maintainable code over clever code.
13. Keep implementations simple and explicit.
14. Do not add functionality that was not requested.
15. Do not use emojis in code, comments, logs, documentation, or user-facing application messages.
16. Keep the entire system runnable locally through Docker Compose.