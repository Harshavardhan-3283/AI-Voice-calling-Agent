"""Short-lived loopback test stack. No dialing, no .env writes, no public CRM or API."""
import asyncio
import logging
import os
import re
import sys
from contextlib import AsyncExitStack
from pathlib import Path

import aiohttp
from aiohttp import web
from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


async def close_process(process):
    if process.returncode is None:
        process.terminate()
        await process.wait()


async def public_health(client, public):
    """Check a new quick tunnel even when the local resolver cached NXDOMAIN."""
    import ipaddress
    from urllib.parse import urlparse

    try:
        async with client.get(public + "/healthz", allow_redirects=False) as response:
            return response.status == 200 and await response.text() == "vobiz-route-ok"
    except aiohttp.ClientConnectorDNSError:
        host = urlparse(public).hostname
        async with client.get("https://cloudflare-dns.com/dns-query",
                              params={"name": host, "type": "A"},
                              headers={"Accept": "application/dns-json"}) as response:
            answers = (await response.json(content_type=None)).get("Answer", [])
        for answer in answers:
            if answer.get("type") != 1 or not ipaddress.IPv4Address(answer["data"]).is_global:
                continue
            async with client.get("https://" + answer["data"] + "/healthz", server_hostname=host,
                                  headers={"Host": host}, allow_redirects=False) as response:
                return response.status == 200 and await response.text() == "vobiz-route-ok"
        return False


async def main():
    load_dotenv(ROOT / ".env")
    if "--catalog-sindhu" in sys.argv:
        import httpx
        from agent.providers import cartesia as profile

        async with httpx.AsyncClient(timeout=10) as client:
            response = await client.get(
                "https://api.cartesia.ai/voices",
                headers={"X-API-Key": os.environ["CARTESIA_API_KEY"], "Cartesia-Version": "2025-04-16"},
                params={"q": "Sindhu", "limit": 100},
            )
        catalog = response.raise_for_status().json()
        voices = catalog if isinstance(catalog, list) else catalog["data"]
        voice, = [v for v in voices if v.get("is_public") and v.get("language") == "te"
                  and v.get("name") == "Sindhu - Conversational Partner"]
        profile.SINDHU_VOICE_ID = voice["id"]
        profile.CARTESIA_VOICE_ALIASES["sindhu"] = voice["id"]
        print("catalog ready", flush=True)
    class Diagnostic(logging.Handler):
        def emit(self, record):
            if str(record.msg).startswith("Voice provider error") and len(record.args) == 4:
                print("provider", *record.args, flush=True)
            if record.exc_info and record.exc_info[0]:
                print("exception", record.module, record.exc_info[0].__name__, flush=True)
            if record.levelno >= logging.ERROR:
                print("failure", record.module, record.lineno, flush=True)
            if record.module == "session" and "opening %s call" in str(record.msg):
                print("worker ready", flush=True)

    logging.basicConfig(handlers=[Diagnostic()], level=logging.INFO, force=True)
    target = os.getenv("VOBIZ_TEST_TO_NUMBER")
    if not target or target != os.getenv("DIAL_ALLOWLIST"):
        raise ValueError("single test number required")
    async with AsyncExitStack() as stack:
        tunnel = await asyncio.create_subprocess_exec(
            "cloudflared", "tunnel", "--url", "http://127.0.0.1:8776", "--no-autoupdate",
            stdout=asyncio.subprocess.DEVNULL, stderr=asyncio.subprocess.PIPE,
        )
        stack.push_async_callback(close_process, tunnel)
        async with asyncio.timeout(45):
            while line := await tunnel.stderr.readline():
                match = re.search(rb"https://[a-z0-9-]+\.trycloudflare\.com", line)
                if match:
                    public = match[0].decode()
                    break
            else:
                raise RuntimeError("tunnel unavailable")

        async def drain():
            async for line in tunnel.stderr:
                if b"Registered tunnel connection" in line:
                    print("tunnel registered", flush=True)

        reader = asyncio.create_task(drain())
        stack.callback(reader.cancel)
        os.environ.update(
            PORT="3016", API_BASE_URL="http://127.0.0.1:3016", STREAM_SERVER_PORT="8777",
            PUBLIC_STREAM_URL=public, PUBLIC_API_URL=public, RECORD_CALLS="true",
            CRM_BACKEND_URL="http://127.0.0.1:8000", WHATSAPP_FOLLOWUP_ENABLED="false",
        )
        api = await asyncio.create_subprocess_exec(
            "node", "--require", "tsx/cjs", "-e",
            "const {app}=require('./src/app.ts');app.listen(3016,'127.0.0.1')",
            cwd=ROOT / "api", stdout=asyncio.subprocess.DEVNULL, stderr=asyncio.subprocess.DEVNULL,
        )
        stack.push_async_callback(close_process, api)
        from agent.call_stream.server import CallStreamServer
        server = CallStreamServer(host="127.0.0.1", port=8777, max_concurrent_calls=1, fake_providers=False)
        await server.start()
        stack.push_async_callback(server.stop)
        client = await stack.enter_async_context(aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=12)))
        edge = web.Application(client_max_size=1024 * 128)
        edge.router.add_get("/vobiz/stream", server.handle_vobiz_stream)
        edge.router.add_post("/vobiz/stream-status", server.handle_vobiz_stream_status)

        async def callback(request):
            if not request.query.get("call_id") or not request.query.get("token"):
                raise web.HTTPForbidden()
            headers = {k: v for k, v in request.headers.items()
                       if k.lower().startswith("x-vobiz-") or k.lower() == "content-type"}
            async with client.post("http://127.0.0.1:3016" + request.path, params=request.query,
                                   headers=headers, data=await request.read(), allow_redirects=False) as res:
                print(request.path, res.status, flush=True)
                return web.Response(body=await res.read(), status=res.status, content_type=res.content_type)

        async def check(_request):
            async with client.get("http://127.0.0.1:3016/health") as res:
                return web.Response(status=res.status, text="vobiz-route-ok")

        edge.router.add_get("/healthz", check)
        for action in ("answer", "status"):
            edge.router.add_post("/webhooks/vobiz/" + action, callback)
        runner = web.AppRunner(edge, access_log=None)
        await runner.setup()
        stack.push_async_callback(runner.cleanup)
        await web.TCPSite(runner, "127.0.0.1", 8776).start()
        for _ in range(75):
            if api.returncode is not None:
                raise RuntimeError("API stopped")
            try:
                if await public_health(client, public):
                    print("ready", flush=True)
                    break
                print("health pending", flush=True)
            except Exception as error:
                print("health", type(error).__name__, flush=True)
            await asyncio.sleep(2)
        else:
            return
        for _ in range(600):
            if tunnel.returncode is not None or api.returncode is not None:
                break
            if Path("logs/qa-stop").is_file() and not server.active_sessions:
                break
            await asyncio.sleep(2)


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except Exception as exc:
        print("startup failed", type(exc).__name__, flush=True)
        sys.exit(1)
