import asyncio
from io import BytesIO
from unittest.mock import patch
from uuid import UUID

import httpx
from docx import Document
from reportlab.pdfgen.canvas import Canvas  # type: ignore[import-untyped]
from sqlalchemy import text

from apps.api.database import settings
from packages.rag import chunks, models
from tests.test_accounts import account
from workers.app import owner_transaction
from workers.ingestion import ingest


def pdf() -> bytes:
    data = BytesIO()
    c = Canvas(data)
    for sentence in ("Benefits overview", "Retirement begins at age 68."):
        c.drawString(60, 700, sentence)
        c.showPage()
    c.save()
    return data.getvalue()


def word() -> bytes:
    output = BytesIO()
    doc = Document()
    doc.add_heading("Benefits", level=1)
    doc.add_paragraph("Group A gets reimbursement.")
    table = doc.add_table(rows=1, cols=2)
    table.cell(0, 0).text = "Transit"
    table.cell(0, 1).text = "24 passes"
    doc.save(output)
    return output.getvalue()


def test_formats_and_limits() -> None:
    async def scenario() -> None:
        async with account() as (client, _):
            files = [
                ("plan.pdf", pdf()),
                ("guide.docx", word()),
                ("list.txt", b"Expenses"),
                ("scan.pdf", b"bad"),
                ("bad.txt", b"ab\x00"),
                ("empty.md", b""),
                ("bad.pdf", b"%PDF-corrupt"),
            ]
            batch = [("files", item) for item in files]
            docs = (await client.post("documents", files=batch)).json()["items"]
            assert [item["status"] for item in docs[3:6]] == ["rejected"] * 3
            assert (await client.get("ingestion-jobs/" + docs[6]["job_id"])).json()[
                "stage"
            ] == "failed"
            for i in range(3):
                doc = docs[i]
                url = f"documents/{doc['document_id']}/versions/{doc['version_id']}/content?preview=true"
                preview = (await client.get(url)).raise_for_status().json()
                assert ["age 68", "Transit | 24 passes", "Expenses"][i] in preview["text"]
                if i == 0:
                    owner = UUID((await client.get("users/me")).json()["id"])
                    with owner_transaction(owner) as db:
                        assert (
                            db.scalar(text("SELECT page FROM chunks WHERE content LIKE '%age 68%'"))
                            == 2
                        )
            with patch.object(settings, "max_pages", 1):
                item = (
                    await client.post("documents", files={"files": ("long.pdf", pdf())})
                ).json()["items"][0]
                assert (await client.get("ingestion-jobs/" + item["job_id"])).json()[
                    "failure_code"
                ] == "too_many_pages"
            with patch.object(settings, "upload_bytes", 2):
                item = (
                    await client.post("documents", files={"files": ("long.txt", b"abc")})
                ).json()["items"][0]
                assert item["reason"] == "too_large"

    asyncio.run(scenario())


async def upload(client: httpx.AsyncClient) -> dict[str, str]:
    return dict(
        (await client.post("documents", files={"files": ("guide.txt", b"First version")})).json()[
            "items"
        ][0]
    )


def test_version_switch_failure_retry_and_cancel() -> None:
    async def scenario() -> None:
        async with account() as (client, _):
            first = await upload(client)
            doc = "documents/" + first["document_id"]
            with patch.object(models, "embed", side_effect=RuntimeError("failure")):
                second = (
                    await client.post(
                        doc + "/versions", files={"file": ("guide.txt", b"Second version")}
                    )
                ).json()["items"][0]
            job = "ingestion-jobs/" + second["job_id"]
            assert (await client.get(job)).json()["stage"] == "failed"
            assert (await client.get(doc)).json()["active_version_id"] == first["version_id"]
            assert (await client.post(job + "/retry")).status_code == 202
            assert (await client.get(doc)).json()["active_version_id"] == second["version_id"]
            assert (
                await client.get(doc + "/versions/" + first["version_id"] + "/content")
            ).content == b"First version"
            with patch("apps.api.documents.schedule"):
                third = (
                    await client.post(
                        doc + "/versions", files={"file": ("guide.txt", b"Third version")}
                    )
                ).json()["items"][0]
                assert (
                    await client.post(doc + "/versions", files={"file": ("new.txt", b"Other")})
                ).status_code == 409
                third_job = "ingestion-jobs/" + third["job_id"]
                assert (await client.post(third_job + "/cancel")).status_code == 200
                assert (await client.get(doc)).json()["active_version_id"] == second["version_id"]
            assert len((await client.get(doc + "/versions")).json()["items"]) == 3
            assert (await client.post(third_job + "/retry")).status_code == 202
            assert (await client.get(doc)).json()["active_version_id"] == third["version_id"]

    asyncio.run(scenario())


def test_delete_before_publish() -> None:
    async def scenario() -> None:
        async with account() as (client, _):
            owner = (await client.get("users/me")).json()["id"]
            with patch("apps.api.documents.schedule"):
                doc = await upload(client)
            from workers.ingestion import transition

            def interrupt(*args: object) -> bool:
                result = transition(*args)  # type: ignore[arg-type]
                if args[-1] == "indexing":
                    asyncio.run(client.delete("documents/" + doc["document_id"]))
                return result

            with patch("workers.ingestion.transition", side_effect=interrupt):
                await asyncio.to_thread(ingest, owner, doc["job_id"], "1")
            assert (await client.get("documents")).json()["items"] == []
            assert not (
                settings.storage_dir / UUID(owner).hex / UUID(doc["version_id"]).hex
            ).exists()

    asyncio.run(scenario())


def test_chunk_offsets_and_overlap() -> None:
    pages = ["# Budget\n\n" + "A reimbursement of fifteen credits. " * 150, "# End\n\nAppendix"]
    passages = chunks.split(pages, True)
    original = "\n\n".join(pages)
    assert len(passages) >= 4 and passages[-1].section == "End"
    assert passages[0].end_offset > passages[1].start_offset
    for passage in passages:
        assert original[passage.start_offset : passage.end_offset] == passage.content
        assert models.count(passage.content) <= settings.chunk_tokens
