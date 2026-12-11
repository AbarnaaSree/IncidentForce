import sys
sys.path.insert(0, "d:\\IncidentForce\\backend")
from app.main import app
m = [str(x) for x in app.user_middleware]
print(m)