"""HTTP routes, one blueprint per area of the workbench."""

from routes import (
    conditions,
    drafts,
    enhancements,
    environments,
    exports,
    ideation,
    incident_analysis,
    incidents,
    interviews,
    knowledge,
    taxonomy,
    workspace,
)

BLUEPRINTS = (
    workspace.blueprint,
    taxonomy.blueprint,
    incidents.blueprint,
    incident_analysis.blueprint,
    conditions.blueprint,
    drafts.blueprint,
    ideation.blueprint,
    exports.blueprint,
    environments.blueprint,
    knowledge.blueprint,
    interviews.blueprint,
    enhancements.blueprint,
)
