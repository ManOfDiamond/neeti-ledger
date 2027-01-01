"""Unit and integration tests for NeetiLedger."""

from __future__ import annotations

import json
import tempfile
import threading
import unittest
from http.server import ThreadingHTTPServer
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from backend import app as app_mod
from backend import database as db_mod
from backend.classifier import (
    classify_government_decision,
    detect_category,
    detect_jurisdiction,
)
from backend.confidence import calculate_confidence_score
from backend.ingestion import build_decision_from_cluster, cluster_articles
from backend.seed_data import BASELINE_DECISIONS
from backend.summarizer import extract_key_points, summarize_texts


class TestClassifier(unittest.TestCase):
    def test_accepts_formal_government_decisions(self) -> None:
        v1 = classify_government_decision(
            "Union Cabinet approves ₹10,000 crore solar irrigation subsidy scheme",
            "The Ministry of Agriculture notified operational guidelines effective April 2026.",
        )
        self.assertTrue(v1["is_decision"])
        self.assertGreaterEqual(v1["decision_score"], 0.6)

        v2 = classify_government_decision(
            "Parliament passes Digital Privacy Amendment Bill",
            "The Act mandates explicit consent notices and takes effect post Gazette notification.",
        )
        self.assertTrue(v2["is_decision"])

    def test_rejects_political_rhetoric_and_noise(self) -> None:
        v1 = classify_government_decision(
            "Opposition leader slams ruling party at massive election rally",
            "Leaders engaged in a fierce war of words ahead of opinion polls and vowed big promises if voted to power.",
        )
        self.assertFalse(v1["is_decision"])

        v2 = classify_government_decision(
            "Opinion: Why the upcoming seat sharing talks could collapse",
            "Column: political speculation over defections and campaign trail speeches.",
        )
        self.assertFalse(v2["is_decision"])

    def test_jurisdiction_and_category_detection(self) -> None:
        self.assertEqual(
            detect_jurisdiction("Karnataka Cabinet clears rural drinking water pipeline scheme"),
            "Karnataka",
        )
        self.assertEqual(
            detect_jurisdiction("Union Cabinet approves national semiconductor mission expansion"),
            "CENTER",
        )
        self.assertEqual(
            detect_category("RBI revises repo rate and updates MSME credit guidelines"),
            "Economy & Tax",
        )


class TestConfidenceEngine(unittest.TestCase):
    def test_official_multi_source_scores_high(self) -> None:
        res = calculate_confidence_score(
            [
                {
                    "domain": "pib.gov.in",
                    "title": "Cabinet approves ₹5,000 crore EV bus subsidy scheme",
                    "excerpt": "Total outlay ₹5,000 crore for 10,000 electric buses effective April 2026.",
                },
                {
                    "domain": "thehindu.com",
                    "title": "Union Cabinet clears ₹5,000 crore electric bus subsidy",
                    "excerpt": "Scheme funds 10,000 electric buses with ₹5,000 crore outlay starting April 2026.",
                },
                {
                    "domain": "indianexpress.com",
                    "title": "₹5,000 crore EV bus subsidy approved for 10,000 buses",
                    "excerpt": "Cabinet sanctions ₹5,000 crore for electric buses effective April 2026.",
                },
            ],
            effective_date="April 2026",
            ministry="Ministry of Heavy Industries",
            summary="The Union Cabinet approved a ₹5,000 crore subsidy to deploy 10,000 electric buses starting April 2026.",
            decision_date="2026-03-01",
        )
        self.assertGreaterEqual(res["score"], 85)
        self.assertEqual(res["level"], "High")
        self.assertTrue(res["official_backed"])
        self.assertEqual(res["source_count"], 3)

    def test_single_unverified_source_scores_low(self) -> None:
        res = calculate_confidence_score(
            [
                {
                    "domain": "random-blog.example",
                    "title": "State may introduce free transit pass",
                    "excerpt": "Unconfirmed report.",
                }
            ],
            effective_date="",
            ministry="",
            summary="Short.",
        )
        self.assertLess(res["score"], 55)
        self.assertEqual(res["level"], "Low")
        self.assertFalse(res["official_backed"])

    def test_deduplicates_same_domain(self) -> None:
        res = calculate_confidence_score(
            [
                {"domain": "https://www.thehindu.com/a", "title": "Policy approved", "excerpt": "Details here."},
                {"domain": "https://thehindu.com/b", "title": "Policy approved follow-up", "excerpt": "Same publisher."},
            ]
        )
        self.assertEqual(res["source_count"], 1)

    def test_penalizes_conflicting_numbers(self) -> None:
        consistent = calculate_confidence_score(
            [
                {"domain": "thehindu.com", "title": "Cabinet clears ₹2,000 crore housing scheme", "excerpt": "Outlay ₹2,000 crore for 50,000 homes."},
                {"domain": "indianexpress.com", "title": "Cabinet clears ₹2,000 crore housing scheme", "excerpt": "Outlay ₹2,000 crore for 50,000 homes."},
            ]
        )
        conflicting = calculate_confidence_score(
            [
                {"domain": "thehindu.com", "title": "Cabinet clears ₹2,000 crore housing scheme", "excerpt": "Outlay ₹2,000 crore for 50,000 homes."},
                {"domain": "indianexpress.com", "title": "Cabinet clears ₹9,500 crore housing scheme", "excerpt": "Outlay ₹9,500 crore for 180,000 homes."},
            ]
        )
        self.assertGreater(consistent["score"], conflicting["score"])


class TestSummarizerAndClustering(unittest.TestCase):
    def test_summarizer_and_key_points(self) -> None:
        texts = [
            "The Ministry of Education approved a ₹4,200 crore scholarship expansion targeting 8 lakh college students. Eligible students from families earning under ₹5 lakh annually will receive direct bank transfers effective July 2026. The program aims to reduce dropout rates across rural districts.",
            "Under the revised scholarship rules, 8 lakh students benefit from ₹4,200 crore direct support starting July 2026.",
        ]
        summary = summarize_texts(texts, headline="Centre expands college scholarship scheme")
        self.assertIn("4,200", summary)
        points = extract_key_points(summary, texts)
        self.assertGreaterEqual(len(points), 1)

    def test_clustering_groups_same_decision(self) -> None:
        articles = [
            {
                "title": "Union Cabinet approves ₹6,000 crore One Nation One Subscription journal scheme",
                "excerpt": "Covers 13,000 journals.",
                "domain": "pib.gov.in",
                "name": "PIB",
                "url": "https://pib.gov.in/",
                "published_at": "2024-11-25",
                "default_jurisdiction": "CENTER",
            },
            {
                "title": "Cabinet approves ₹6,000 crore One Nation One Subscription scheme for research journals",
                "excerpt": "Helps 1.8 crore students.",
                "domain": "thehindu.com",
                "name": "The Hindu",
                "url": "https://thehindu.com/",
                "published_at": "2024-11-26",
                "default_jurisdiction": "AUTO",
            },
            {
                "title": "Maharashtra notifies revised electric vehicle toll waiver policy",
                "excerpt": "Zero toll on expressways.",
                "domain": "indianexpress.com",
                "name": "Indian Express",
                "url": "https://indianexpress.com/",
                "published_at": "2025-04-29",
                "default_jurisdiction": "AUTO",
            },
        ]
        clusters = cluster_articles(articles)
        self.assertEqual(len(clusters), 2)
        merged = build_decision_from_cluster(clusters[0])
        self.assertEqual(len(merged["sources"]), 2)
        self.assertEqual(merged["jurisdiction"], "CENTER")
        self.assertEqual(merged["first_reported_at"], "2024-11-25")

    def test_first_reported_timestamp_picks_earliest_source(self) -> None:
        cluster = [
            {
                "title": "Delhi Cabinet approves smart solar bus depot project",
                "excerpt": "Later report.",
                "domain": "thehindu.com",
                "name": "The Hindu",
                "url": "https://thehindu.com/",
                "published_at": "2027-01-01T09:30:00+00:00",
                "default_jurisdiction": "Delhi",
            },
            {
                "title": "Delhi Cabinet approves smart solar bus depot project for 2027",
                "excerpt": "Earlier report.",
                "domain": "indianexpress.com",
                "name": "The Indian Express",
                "url": "https://indianexpress.com/",
                "published_at": "2027-01-01T06:15:00+00:00",
                "default_jurisdiction": "Delhi",
            },
        ]
        merged = build_decision_from_cluster(cluster)
        self.assertEqual(merged["first_reported_at"], "2027-01-01T06:15:00+00:00")
        self.assertEqual(merged["decision_date"], "2027-01-01")

    def test_all_states_covered_in_rss_feeds_and_no_cross_state_merge(self) -> None:
        from backend.config import ALL_STATES_AND_UTS, RSS_FEEDS

        covered = {f["default_jurisdiction"] for f in RSS_FEEDS}
        missing = [s for s in ALL_STATES_AND_UTS if s not in covered]
        self.assertEqual(missing, [], f"States missing from RSS_FEEDS: {missing}")

        cross_state = [
            {
                "title": "Bihar cabinet approves rural drinking water pipeline expansion",
                "excerpt": "Covers villages.",
                "domain": "thehindu.com",
                "name": "The Hindu",
                "url": "https://thehindu.com/",
                "published_at": "2027-01-01T06:00:00+00:00",
                "default_jurisdiction": "Bihar",
            },
            {
                "title": "Assam cabinet approves rural drinking water pipeline expansion",
                "excerpt": "Covers villages.",
                "domain": "indianexpress.com",
                "name": "Indian Express",
                "url": "https://indianexpress.com/",
                "published_at": "2027-01-01T06:05:00+00:00",
                "default_jurisdiction": "Assam",
            },
        ]
        clusters = cluster_articles(cross_state)
        self.assertEqual(len(clusters), 2)


class TestApiIntegration(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.test_db = Path(self.tmp.name) / "test.db"
        self.orig_db = db_mod.DB_PATH
        db_mod.DB_PATH = self.test_db
        app_mod.init_db(self.test_db)
        for item in BASELINE_DECISIONS:
            app_mod.upsert_decision(item, db_path=self.test_db)

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), app_mod.NeetiHandler)
        self.port = self.server.server_address[1]
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()

    def tearDown(self) -> None:
        self.server.shutdown()
        self.server.server_close()
        db_mod.DB_PATH = self.orig_db
        self.tmp.cleanup()

    def _req(self, method: str, path: str, body: dict | None = None):
        data = json.dumps(body).encode("utf-8") if body is not None else None
        req = Request(
            f"http://127.0.0.1:{self.port}{path}",
            data=data,
            method=method,
            headers={"Content-Type": "application/json"},
        )
        with urlopen(req, timeout=5) as resp:
            return resp.status, json.loads(resp.read().decode("utf-8"))

    def test_meta_and_filtering_endpoints(self) -> None:
        status, health = self._req("GET", "/api/health")
        self.assertEqual(status, 200)
        self.assertEqual(health["status"], "ok")

        _, meta = self._req("GET", "/api/meta")
        tab_ids = [t["id"] for t in meta["primary_tabs"]]
        self.assertIn("ALL", tab_ids)
        self.assertIn("CENTER", tab_ids)
        self.assertIn("Maharashtra", tab_ids)
        self.assertEqual(meta["total_decisions"], len(BASELINE_DECISIONS))

        _, all_res = self._req("GET", "/api/decisions?jurisdiction=ALL")
        _, center_res = self._req("GET", "/api/decisions?jurisdiction=CENTER")
        _, mh_res = self._req("GET", "/api/decisions?jurisdiction=Maharashtra")
        self.assertEqual(all_res["metrics"]["total"], len(BASELINE_DECISIONS))
        self.assertTrue(all(i["jurisdiction"] == "CENTER" for i in center_res["items"]))
        self.assertTrue(all(i["jurisdiction"] == "Maharashtra" for i in mh_res["items"]))
        self.assertGreater(center_res["metrics"]["total"], 0)
        self.assertGreater(mh_res["metrics"]["total"], 0)

    def test_analyze_save_bookmark_delete_lifecycle(self) -> None:
        # Reject rhetoric noise on POST /api/decisions
        noise_payload = {
            "headline": "Leader slams rivals at election rally and promises miracles",
            "sources": [{"url": "https://ndtv.com", "excerpt": "War of words at public meeting ahead of opinion polls."}],
        }
        with self.assertRaises(HTTPError) as ctx:
            self._req("POST", "/api/decisions", noise_payload)
        self.assertEqual(ctx.exception.code, 422)

        # Valid multi-source policy submission
        valid_payload = {
            "headline": "Tamil Nadu Cabinet approves ₹850 crore urban flood drainage project",
            "jurisdiction": "Tamil Nadu",
            "effective_date": "May 2026",
            "sources": [
                {
                    "url": "https://www.tn.gov.in/",
                    "excerpt": "Tamil Nadu Cabinet approved ₹850 crore for stormwater drainage covering 12 municipal zones effective May 2026.",
                },
                {
                    "url": "https://www.thehindu.com/",
                    "excerpt": "State clears ₹850 crore urban flood drainage works across 12 municipal zones starting May 2026.",
                },
            ],
        }
        status, saved_res = self._req("POST", "/api/decisions", valid_payload)
        self.assertEqual(status, 201)
        new_id = saved_res["saved"]["id"]
        self.assertGreaterEqual(saved_res["saved"]["confidence_score"], 80)

        # Bookmark toggle
        _, bm = self._req("POST", f"/api/decisions/{new_id}/bookmark")
        self.assertTrue(bm["is_bookmarked"])

        # Delete
        _, dl = self._req("DELETE", f"/api/decisions/{new_id}")
        self.assertTrue(dl["deleted"])

    def test_retention_pruning_keeps_bookmarked_and_recent(self) -> None:
        base_item = {
            "headline": "Cabinet approves old live test scheme",
            "jurisdiction": "CENTER",
            "category": "Economy & Tax",
            "decision_type": "Cabinet Approval",
            "status": "Approved",
            "ministry": "Ministry of Finance",
            "effective_date": "TBD",
            "summary": "A test policy decision used to verify retention pruning preserves bookmarked and recent entries.",
            "key_points": ["Test point."],
            "tags": ["test"],
            "origin": "live",
            "sources": [{"domain": "pib.gov.in", "title": "Test", "excerpt": "Test policy decision."}],
        }
        old_unbm = db_mod.upsert_decision({**base_item, "slug": "live-old-unbm", "decision_date": "2020-01-01"}, db_path=self.test_db)
        old_bm = db_mod.upsert_decision({**base_item, "slug": "live-old-bm", "decision_date": "2020-01-02"}, db_path=self.test_db)
        recent = db_mod.upsert_decision({**base_item, "slug": "live-recent", "decision_date": "2026-12-30"}, db_path=self.test_db)
        db_mod.toggle_bookmark(old_bm, db_path=self.test_db)

        pruned = db_mod.prune_old_decisions(retention_days=90, db_path=self.test_db)
        self.assertEqual(pruned, 1)
        self.assertIsNone(db_mod.get_decision_by_id(old_unbm, db_path=self.test_db))
        self.assertIsNotNone(db_mod.get_decision_by_id(old_bm, db_path=self.test_db))
        self.assertIsNotNone(db_mod.get_decision_by_id(recent, db_path=self.test_db))

    def test_get_sync_cron_secret_guard(self) -> None:
        import os
        from unittest.mock import patch

        os.environ["CRON_SECRET"] = "test-secret-123"
        try:
            with self.assertRaises(HTTPError) as ctx:
                self._req("GET", "/api/sync")
            self.assertEqual(ctx.exception.code, 401)

            fake_res = {"status": "ok", "message": "mock synced", "feeds_ok": 1, "feeds_failed": 0}
            with patch.object(app_mod, "sync_live_feeds", return_value=fake_res):
                req = Request(
                    f"http://127.0.0.1:{self.port}/api/sync",
                    headers={"Authorization": "Bearer test-secret-123"},
                )
                with urlopen(req, timeout=5) as resp:
                    self.assertEqual(resp.status, 200)
                    payload = json.loads(resp.read().decode("utf-8"))
                    self.assertEqual(payload["status"], "ok")
        finally:
            os.environ.pop("CRON_SECRET", None)


if __name__ == "__main__":
    unittest.main()
