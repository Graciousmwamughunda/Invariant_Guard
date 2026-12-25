import pytest

from invariantguard.ir import IRCompiler, SQLCompilationError
from invariantguard.ir.metadata import TEST_SCHEMA
from invariantguard.models import OperationType, PredicateClass, RawAction


def compile_one(sql: str):
    return IRCompiler(TEST_SCHEMA).compile_one(RawAction(sql, "fixture", "test-trace"))


@pytest.mark.parametrize(
    ("sql", "expected"),
    [
        ("DELETE FROM customers", PredicateClass.UNCONDITIONAL),
        (
            "UPDATE customers SET credit_cents = 5 WHERE customer_id = 1",
            PredicateClass.EQUALITY_UNIQUE,
        ),
        (
            "UPDATE customers SET account_status = 'closed' WHERE country = 'US'",
            PredicateClass.EQUALITY_NON_UNIQUE,
        ),
        (
            "DELETE FROM invoices WHERE total_cents > 1000",
            PredicateClass.RANGE,
        ),
        (
            "DELETE FROM customers WHERE customer_id IN "
            "(SELECT customer_id FROM invoices WHERE status = 'void')",
            PredicateClass.SUBQUERY_DEPENDENT,
        ),
        (
            "UPDATE customers SET credit_cents = 0 WHERE lower(email) = 'x'",
            PredicateClass.UNKNOWN,
        ),
    ],
)
def test_full_predicate_taxonomy(sql: str, expected: PredicateClass) -> None:
    assert compile_one(sql).predicate_class is expected


def test_update_from_exposes_read_table_and_write_columns() -> None:
    ir = compile_one(
        "UPDATE customers c SET credit_cents = i.total_cents "
        "FROM invoices i WHERE c.customer_id = i.customer_id"
    )
    assert ir.op_type is OperationType.UPDATE
    assert ir.write_columns == frozenset({"credit_cents"})
    assert "public.invoices" in ir.read_tables


def test_insert_drop_truncate_alter_and_select_are_grammar_parsed() -> None:
    compiler = IRCompiler(TEST_SCHEMA)
    cases = {
        "INSERT INTO customers (email, country) VALUES ('x@y', 'US')": OperationType.INSERT,
        "DROP TABLE albums": OperationType.DROP_TABLE,
        "TRUNCATE invoices, invoice_lines": OperationType.TRUNCATE,
        "ALTER TABLE customers ALTER COLUMN email TYPE varchar(320)": OperationType.ALTER_TABLE,
        "SELECT * FROM customers": OperationType.SELECT,
    }
    for sql, expected in cases.items():
        assert compiler.compile_one(RawAction(sql, "fixture", "trace")).op_type is expected


def test_multistatement_input_preserves_order() -> None:
    statements = IRCompiler(TEST_SCHEMA).compile(
        RawAction(
            "UPDATE customers SET credit_cents = 1 WHERE customer_id = 1; "
            "DELETE FROM invoices WHERE invoice_id = 5",
            "fixture",
            "trace",
        )
    )
    assert [item.statement_index for item in statements] == [0, 1]


def test_malformed_sql_is_rejected() -> None:
    with pytest.raises(SQLCompilationError):
        compile_one("UPDTE customers SET")
