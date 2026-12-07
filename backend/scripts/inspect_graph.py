"""Independent graph inspection — opens the existing Relate store read-only.

This simulates how a judge/evaluator can inspect the stored graph without
going through the FastAPI application.
"""

import relate

STORE_PATH = "./data/incidentforce.rl"

db = relate.connect(STORE_PATH)

print("=== All nodes ===")
for row in db.execute("MATCH (n) RETURN labels(n) AS labels, n.id AS id, n.name AS name LIMIT 25"):
    print(f"  {row['labels']} id={row['id']} name={row['name']}")

print("\n=== All relationships ===")
for row in db.execute("MATCH (a)-[r]->(b) RETURN type(r) AS type, a.id AS src, b.id AS dst LIMIT 25"):
    print(f"  ({row['src']})-[{row['type']}]->({row['dst']})")

print("\n=== Incident AFFECTS Service ===")
for row in db.execute("MATCH (i:Incident)-[r:AFFECTS]->(s:Service) RETURN i.id, s.name, r.impact_level"):
    print(f"  {row['i.id']} -[:AFFECTS {{impact_level: {row['r.impact_level']}}}]-> ({row['s.name']})")

print("\n=== Evidence SUPPORTS Incident ===")
for row in db.execute("MATCH (e:Evidence)-[r:SUPPORTS]->(i:Incident) RETURN e.id, i.id, r.support_strength"):
    print(f"  {row['e.id']} -[:SUPPORTS {{strength: {row['r.support_strength']}}}]-> ({row['i.id']})")

db.close()
print("\nIndependent inspection complete.")
