"""Create the original five tasks through the API on a fresh experiment volume."""
import json
from pathlib import Path
from urllib.request import Request, urlopen

root = Path(__file__).resolve().parent
folder = root / 'evidence'
folder.mkdir(exist_ok=True)
if (folder / 'original-five.json').exists():
    raise SystemExit('Original record evidence already exists; refusing to overwrite it')
headers = {'Authorization': 'Bearer demo-b-token', 'Content-Type': 'application/json'}
log = []

def call(method, body=None):
    req = Request('http://127.0.0.1:8083/tasks', headers=headers, method=method,
                  data=None if body is None else json.dumps(body).encode())
    with urlopen(req, timeout=10) as response:
        code, records = response.status, json.load(response)
    log.append(dict(method=method, status=code, request_body=body, response=records))
    return code, records

code, records = call('GET')
if code != 200 or records != []:
    raise SystemExit('Use a new empty experiment volume')
for title in ['Prepare a price estimate', 'Check repair order', 'Order spare parts',
              'Pack customer order', 'Send completion message']:
    code, _ = call('POST', {'title': title})
    if code != 201:
        raise SystemExit('Task creation failed')
code, records = call('GET')
if code != 200 or len(records) != 5:
    raise SystemExit('Expected five tasks')
(folder / 'original-five.json').write_text(json.dumps(records, indent=2) + '\n')
(folder / 'create-five-requests.json').write_text(json.dumps(log, indent=2) + '\n')
print('Tenant B | GET /tasks: HTTP 200')
for row in records:
    print(row['id'], row['status'], row['title'])
print('Verified: five original tasks')
