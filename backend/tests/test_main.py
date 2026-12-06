import subprocess
import sys

from httpx import AsyncClient

from app.core.config import settings


async def test_a_browser_may_read_the_download_filename_across_origins(
    client: AsyncClient,
) -> None:
    """The filename of a saved page travels in a header, not in the body.

    Content-Disposition is not safelisted, so without this the page reads
    nothing and has to guess a name — but only when the frontend is served
    from its own port, which is exactly the arrangement tests run against.
    """
    response = await client.get(
        f"{settings.API_V1_STR}/openapi.json",
        headers={"Origin": settings.FRONTEND_HOST},
    )

    exposed = {
        name.strip().lower()
        for name in response.headers.get("access-control-expose-headers", "").split(",")
    }
    assert "content-disposition" in exposed


def test_the_server_starts_without_langchain() -> None:
    """LangChain and the model SDKs load on the first chat (ai.md)."""
    probe = (
        "import sys; import app.main; "
        "print(sorted(m for m in ('langchain', 'langchain_core', 'langgraph',"
        " 'langchain_typesafe', 'openai', 'anthropic', 'google.genai')"
        " if m in sys.modules))"
    )
    shown = subprocess.run(
        [sys.executable, "-c", probe], capture_output=True, text=True, check=True
    ).stdout.splitlines()

    assert shown[-1:] == ["[]"]
