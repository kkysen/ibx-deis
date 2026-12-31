"""The order that `scripts/deis_pdf.py` puts the DEIS's documents in."""

from ibx_deis.files import load_toml
from scripts.deis_pdf import LIST, DocumentList, order_key


def test_order() -> None:
    ordered = [
        "Cover and Table of Contents",
        "Executive Summary",
        "Chapter 2 - Project Alternatives",
        "Chapter 5 - Transportation",
        "Chapter 5A - Regional Transportation",
        "Chapter 10 - Air Quality",
        "Appendix 2A - Metropolitan Avenue Alternatives Memorandum",
        "Appendix 3A - Land Use, Zoning, and Public Policy",
        "Appendix 5B-1 - Future Volume Development Assumptions",
        "Appendix 5B-2 - Existing Traffic Counts",
        "Appendix 5C - Parking",
        "Appendix 11E - CNE Noise Abatement Figures",
        "Appendix 11F - Vibration Impact Areas",
        "Final Scoping Document",
    ]
    assert sorted(reversed(ordered), key=order_key) == ordered


def test_list_is_in_order_and_complete() -> None:
    listed = load_toml(LIST, DocumentList)
    documents = listed["document"]
    assert documents == sorted(documents, key=lambda d: order_key(d["title"]))
    assert len({d["number"] for d in documents}) == len(documents) == 64
