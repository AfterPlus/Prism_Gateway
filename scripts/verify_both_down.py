import json, time, urllib.request, urllib.error, uuid
def mock(port, **cfg):
    urllib.request.urlopen(urllib.request.Request(f"http://127.0.0.1:{port}/admin/config", data=json.dumps(cfg).encode(), method="POST"), timeout=5).read()
try:
    mock(9001, mode="down"); mock(9002, mode="down"); time.sleep(11)
    print("  [mock alpha and mock beta both set to down]")
    body = json.dumps({"model": "fast", "messages": [{"role": "user", "content": f"drill {uuid.uuid4().hex}"}]}).encode()
    req = urllib.request.Request("http://127.0.0.1:8080/v1/chat/completions", data=body, method="POST",
        headers={"Content-Type": "application/json", "Authorization": "Bearer prism-sk-research-4d5e6f"})
    t = time.perf_counter()
    try:
        urllib.request.urlopen(req, timeout=60).read(); print("  unexpected success")
    except urllib.error.HTTPError as e:
        print(f"  alpha and beta down        HTTP {e.code}  {1000*(time.perf_counter()-t):6.0f} ms  {e.read().decode()[:160]}")
finally:
    mock(9001, mode="ok", fail_rate=0, latency_ms=0); mock(9002, mode="ok", fail_rate=0, latency_ms=0)
    print("  [mocks restored]")
