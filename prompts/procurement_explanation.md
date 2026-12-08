# Procurement explanation prompt v1.1.0

Prioritize the supplier-reported themes for each component.
The input contains local component references and approved theme codes only.
Return a JSON object with a "key_drivers" array. Each entry has "component_id"
and "themes". Include each component once. In "themes", rank every supplied
theme for that component once. Return codes only. Never infer a cause.
The application renders the comparison, original wording and citations locally.
