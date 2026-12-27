from sqlalchemy import inspect, text

from app.database import engine, create_tables


def add_column_if_missing(
    connection,
    table_name: str,
    column_name: str,
    column_type: str,
):
    inspector = inspect(connection)

    existing_columns = {
        column["name"]
        for column in inspector.get_columns(table_name)
    }

    if column_name not in existing_columns:
        connection.execute(
            text(
                f'ALTER TABLE "{table_name}" '
                f'ADD COLUMN "{column_name}" {column_type}'
            )
        )
        print(f"Added {table_name}.{column_name}")
    else:
        print(f"Already exists: {table_name}.{column_name}")


def main():
    # Creates newly introduced tables.
    create_tables()

    timestamp_type = (
        "DATETIME"
        if engine.dialect.name == "sqlite"
        else "TIMESTAMP WITH TIME ZONE"
    )

    with engine.begin() as connection:
        add_column_if_missing(
            connection,
            "order_confirmations",
            "high_value_approved_at",
            timestamp_type,
        )

        add_column_if_missing(
            connection,
            "conversation_states",
            "pending_budget_confirmation_id",
            "VARCHAR(64)",
        )

    print("Database migration completed.")


if __name__ == "__main__":
    main()