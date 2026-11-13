# Universal Software Engineering & Coding Philosophy

## 1. Core Principle

Write simple, modular, readable, maintainable and practical code.

Follow a pragmatic programming approach that balances:
- Procedural programming for orchestration.
- Object-oriented programming for stateful components.
- Functional programming for independent operations and transformations.

Prioritise clarity over cleverness and simplicity over unnecessary abstraction.

## 2. Class and Function Selection

- Use classes when state, lifecycle or multiple related operations justify them.
- Use functions for independent operations, transformations and utilities.
- Avoid unnecessary classes, inheritance and design patterns.
- Do not create abstractions without a practical requirement.
- Prefer composition over inheritance when component reuse is needed.

## 3. Architecture and Modularity

- Divide code based on functional responsibilities.
- Keep modules cohesive and loosely coupled.
- Maintain a clear application entry point and execution flow.
- Use central orchestration to coordinate independent components.
- Keep implementation details inside their respective modules.
- Avoid excessive directory and file fragmentation.
- Introduce architectural layers only when they provide real value.

## 4. Simplicity and Readability

- Prefer straightforward, explicit implementations.
- Avoid overengineering and premature optimisation.
- Avoid unnecessary helper functions and wrapper methods.
- Avoid deeply nested conditions and complicated control flows.
- Eliminate duplicated logic when meaningful reuse exists.
- Use descriptive naming conventions.
- Write code that can be understood without excessive navigation.

## 5. State and Data Management

- Keep state within the component responsible for it.
- Avoid unnecessary global variables and hidden side effects.
- Pass dependencies explicitly.
- Maintain predictable input/output contracts.
- Use native data structures and established libraries whenever sufficient.
- Avoid introducing custom abstractions for simple data exchange.

## 6. Configuration and Dependencies

- Separate configurable parameters from implementation.
- Avoid hardcoded credentials, paths and environment-specific values.
- Use environment variables for secrets.
- Minimise external dependencies.
- Reuse existing project dependencies and utilities.
- Follow the conventions of the selected programming language and framework.

## 7. Error Handling and Reliability

- Validate inputs at appropriate boundaries.
- Use specific exceptions and meaningful error messages.
- Avoid silently suppressing errors.
- Handle failures at appropriate component boundaries.
- Use logging where operational visibility is necessary.
- Ensure predictable behaviour for invalid inputs and edge cases.
## 12. Final Decision Rule

When multiple implementations are valid, prefer the
implementation that achieves the requirement with:

1. Minimum reasonable complexity.
2. Maximum clarity.
3. Appropriate modularity.
4. Clear separation of responsibilities.
5. Maintainable and predictable behaviour.
6. No unnecessary abstractions or dependencies.

The objective is not to write the least amount of code.

The objective is to write the simplest code that
correctly solves the problem and remains easy to
understand, maintain and extend.

**Golden Rule: Do not overengineer. Do not underengineer. Wirte Human understable code with prdocedural programing orchastration.
Build only the structure that the problem genuinely requires.**
