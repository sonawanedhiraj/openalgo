"""A test that swaps ``Base.query`` must not leak it into the next test."""

import database.sandbox_db as sandbox_db

ORIGINAL = vars(sandbox_db.Base)["query"]


def test_a_swap_without_cleanup():
    sandbox_db.Base.query = None


def test_b_next_test_sees_the_original():
    assert vars(sandbox_db.Base)["query"] is ORIGINAL
