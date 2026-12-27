"""The crosswalk may only cite ISO 42001 controls and NIST categories that exist."""
import re

import pytest

from air_blackbox.compliance.standards_map import (
    STANDARDS_CROSSWALK, generate_crosswalk_report, get_checks_for_iso_clause, render_crosswalk_markdown)

# ISO/IEC 42001:2023, Annex A (38 controls) plus the clauses the crosswalk uses.
ISO_42001 = {
    "6.1.2": "AI risk assessment", "6.1.3": "AI risk treatment", "7.5": "Documented information",
    "A.2.2": "AI policy", "A.2.3": "Alignment with other organizational policies", "A.2.4": "Review of the AI policy",
    "A.3.2": "AI roles and responsibilities", "A.3.3": "Reporting of concerns",
    "A.4.2": "Resource documentation", "A.4.3": "Data resources", "A.4.4": "Tooling resources",
    "A.4.5": "System and computing resources", "A.4.6": "Human resources",
    "A.5.2": "AI system impact assessment process", "A.5.3": "Documentation of AI system impact assessments",
    "A.5.4": "Assessing AI system impact on individuals or groups of individuals",
    "A.5.5": "Assessing societal impacts of AI systems",
    "A.6.1.2": "Objectives for responsible development of AI system",
    "A.6.1.3": "Processes for responsible AI system design and development",
    "A.6.2.2": "AI system requirements and specification", "A.6.2.3": "Documentation of AI system design and development",
    "A.6.2.4": "AI system verification and validation", "A.6.2.5": "AI system deployment",
    "A.6.2.6": "AI system operation and monitoring", "A.6.2.7": "AI system technical documentation",
    "A.6.2.8": "AI system recording of event logs",
    "A.7.2": "Data for development and enhancement of AI system", "A.7.3": "Acquisition of data",
    "A.7.4": "Quality of data for AI systems", "A.7.5": "Data provenance", "A.7.6": "Data preparation",
    "A.8.2": "System documentation and information for users", "A.8.3": "External reporting",
    "A.8.4": "Communication of incidents", "A.8.5": "Information for interested parties",
    "A.9.2": "Processes for responsible use of AI systems", "A.9.3": "Objectives for responsible use of AI system",
    "A.9.4": "Intended use of the AI system",
    "A.10.2": "Allocating responsibilities", "A.10.3": "Suppliers", "A.10.4": "Customers",
}
NIST_CATEGORIES = {"GOVERN": 6, "MAP": 5, "MEASURE": 4, "MANAGE": 4}


@pytest.mark.parametrize("category", STANDARDS_CROSSWALK)
def test_iso_controls_exist_with_the_right_title(category):
    for entry in STANDARDS_CROSSWALK[category]["iso_42001"]:
        number, title = re.fullmatch(r"(\S+) \((.+)\)", entry).groups()
        assert ISO_42001.get(number) == title, entry


@pytest.mark.parametrize("category", STANDARDS_CROSSWALK)
def test_nist_categories_exist(category):
    for entry in STANDARDS_CROSSWALK[category]["nist_ai_rmf"]:
        function, number = entry.split()
        assert 1 <= int(number) <= NIST_CATEGORIES[function], entry


def test_event_logs_map_to_record_keeping():
    assert get_checks_for_iso_clause("A.6.2.8") == ["record_keeping"]


def test_report_shows_the_corrected_names():
    report = generate_crosswalk_report([{"category": "record_keeping", "status": "pass"}])
    assert "A.6.2.8 (AI system recording of event logs)" in render_crosswalk_markdown(report)
