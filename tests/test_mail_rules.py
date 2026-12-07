from __future__ import annotations

import importlib.util
from pathlib import Path
import unittest

PATH = Path(__file__).resolve().parents[1] / "custom_components" / "duon_gaz" / "mail_rules.py"
SPEC = importlib.util.spec_from_file_location("duon_gaz_mail_rules_test", PATH)
assert SPEC is not None and SPEC.loader is not None
MODULE = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(MODULE)


class MailRulesTests(unittest.TestCase):
    def matches(self, subject, sender="sender@example.invalid", attachments=True):
        return MODULE.is_matching_invoice_message(
            {
                "subject": subject,
                "from": {"emailAddress": {"address": sender}},
                "hasAttachments": attachments,
            },
            sender="sender@example.invalid",
            subject="Duon e-faktura",
        )

    def test_exact_and_suffixes(self):
        for subject in (
            "Duon e-faktura",
            "Duon e-faktura i pismo",
            "DUON  E-FAKTURA   I PISMO",
            "Duon e-faktura – informacja",
            "Duon e-faktura: zawiadomienie",
            "Informacja o wprowadzeniu nowej taryfy dla paliw gazowych",
            "DUON - Informacja o wprowadzeniu nowej taryfy",
        ):
            with self.subTest(subject=subject):
                self.assertTrue(self.matches(subject))

    def test_unrelated_subjects(self):
        for subject in (
            "Informacja",
            "Inna Duon e-faktura",
            "Duon e-fakturax",
            "Duon e-faktura:",
            "",
            None,
        ):
            with self.subTest(subject=subject):
                self.assertFalse(self.matches(subject))

    def test_sender_and_attachments_remain_mandatory(self):
        self.assertFalse(self.matches("Duon e-faktura i pismo", "other@example.invalid"))
        self.assertFalse(self.matches("Duon e-faktura i pismo", attachments=False))
        self.assertTrue(self.matches("Duon e-faktura", " SENDER@EXAMPLE.INVALID "))

    def test_missing_configuration_and_malformed_sender(self):
        self.assertFalse(MODULE.is_matching_invoice_message(
            {"subject": "Anything", "from": None, "hasAttachments": True},
            sender="", subject=""
        ))
        self.assertFalse(MODULE.is_matching_invoice_message(
            {"subject": "Duon e-faktura", "from": None, "hasAttachments": True},
            sender="sender@example.invalid", subject="Duon e-faktura"
        ))
