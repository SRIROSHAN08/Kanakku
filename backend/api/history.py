import json
import sqlite3

from fastapi import APIRouter, Depends, HTTPException

from backend.api.dependencies import current_user_with_csrf, get_connection, get_current_user
from backend.core.database import record_event

router = APIRouter(prefix="/api/history", tags=["history"])


@router.get("/state")
def history_state(
    user: dict = Depends(get_current_user),
    connection: sqlite3.Connection = Depends(get_connection),
) -> dict:
    can_undo = connection.execute(
        "SELECT 1 FROM action_history WHERE user_id = ? AND is_undone = 0 LIMIT 1",
        (user["id"],),
    ).fetchone()
    can_redo = connection.execute(
        "SELECT 1 FROM action_history WHERE user_id = ? AND is_undone = 1 LIMIT 1",
        (user["id"],),
    ).fetchone()
    return {"can_undo": can_undo is not None, "can_redo": can_redo is not None}


def undo_entry_action(connection: sqlite3.Connection, user_id: int, action: sqlite3.Row) -> None:
    entry = connection.execute(
        "SELECT * FROM entries WHERE id = ? AND user_id = ?",
        (action["entry_id"], user_id),
    ).fetchone()
    if not entry:
        raise HTTPException(status_code=409, detail="This expense can no longer be changed")
    if action["action_type"] == "repayment_recorded":
        if entry["type"] != "reimbursement" or entry["is_voided"]:
            raise HTTPException(status_code=409, detail="This repayment can no longer be undone")
        connection.execute("UPDATE entries SET is_voided = 1 WHERE id = ? AND user_id = ?", (entry["id"], user_id))
        return
    if action["action_type"] == "loan_repayment_recorded":
        if entry["type"] != "expense" or entry["category"] != "Loan repayment" or entry["is_voided"]:
            raise HTTPException(status_code=409, detail="This loan repayment can no longer be undone")
        connection.execute("UPDATE entries SET is_voided = 1 WHERE id = ? AND user_id = ?", (entry["id"], user_id))
        return
    if action["action_type"] in {"entry_created", "shared_expense_created"}:
        if entry["is_voided"]:
            raise HTTPException(status_code=409, detail="This expense is already undone")
        active_repayments = connection.execute(
            """
            SELECT 1 FROM entries WHERE related_id = ? AND user_id = ?
                AND is_voided = 0
                AND (type = 'reimbursement' OR (type = 'expense' AND category = 'Loan repayment'))
            LIMIT 1
            """,
            (entry["id"], user_id),
        ).fetchone()
        settled_members = connection.execute(
            """
            SELECT 1 FROM shared_members m JOIN shared_expenses s ON s.id = m.shared_expense_id
            WHERE s.entry_id = ? AND s.user_id = ? AND m.status != 'pending' LIMIT 1
            """,
            (entry["id"], user_id),
        ).fetchone()
        if active_repayments or settled_members:
            raise HTTPException(status_code=409, detail="Undo linked repayments before undoing this expense")
        connection.execute("UPDATE entries SET is_voided = 1 WHERE id = ? AND user_id = ?", (entry["id"], user_id))
        connection.execute("UPDATE shared_expenses SET is_voided = 1 WHERE entry_id = ? AND user_id = ?", (entry["id"], user_id))
        return
    if action["action_type"] == "borrowing_created":
        if entry["is_voided"]:
            raise HTTPException(status_code=409, detail="This borrowing is already undone")
        active_repayments = connection.execute(
            """
            SELECT 1 FROM entries WHERE related_id = ? AND user_id = ? AND type = 'expense'
                AND category = 'Loan repayment' AND is_voided = 0 LIMIT 1
            """,
            (entry["id"], user_id),
        ).fetchone()
        if active_repayments:
            raise HTTPException(status_code=409, detail="Undo linked loan repayments before undoing this borrowing")
        connection.execute("UPDATE entries SET is_voided = 1 WHERE id = ? AND user_id = ?", (entry["id"], user_id))
        return
    if action["action_type"] == "entry_deleted":
        if not entry["is_voided"]:
            raise HTTPException(status_code=409, detail="This expense is already restored")
        connection.execute("UPDATE entries SET is_voided = 0 WHERE id = ? AND user_id = ?", (entry["id"], user_id))
        connection.execute("UPDATE shared_expenses SET is_voided = 0 WHERE entry_id = ? AND user_id = ?", (entry["id"], user_id))
        return
    if action["action_type"] == "entry_updated":
        if entry["is_voided"]:
            raise HTTPException(status_code=409, detail="Restore the expense before undoing its edit")
        restore_entry_state(connection, user_id, entry, json.loads(action["previous_json"] or "{}"))
        return
    if action["action_type"] == "entry_deleted_redo":
        connection.execute("UPDATE entries SET is_voided = 1 WHERE id = ? AND user_id = ?", (entry["id"], user_id))
        connection.execute("UPDATE shared_expenses SET is_voided = 1 WHERE entry_id = ? AND user_id = ?", (entry["id"], user_id))
        return
    raise HTTPException(status_code=409, detail="This action can no longer be undone")


def restore_entry_state(connection: sqlite3.Connection, user_id: int, entry: sqlite3.Row, state: dict) -> None:
    split = connection.execute(
        "SELECT * FROM shared_expenses WHERE entry_id = ? AND user_id = ?",
        (entry["id"], user_id),
    ).fetchone()
    amount = state.get("amount", entry["amount"])
    note = state.get("note", entry["note"])
    entry_date = state.get("date", entry["entry_date"])
    if split:
        category = state.get("category", split["category"])
        member_count = state.get("member_count", split["member_count"])
        settled = connection.execute(
            "SELECT 1 FROM shared_members WHERE shared_expense_id = ? AND status != 'pending' LIMIT 1",
            (split["id"],),
        ).fetchone()
        if settled:
            raise HTTPException(status_code=409, detail="Undo member settlements before changing this split")
        connection.execute(
            """
            UPDATE shared_expenses SET total_amount = ?, category = ?, note = ?, entry_date = ?,
                member_count = ? WHERE id = ? AND user_id = ?
            """,
            (amount, category, note, entry_date, member_count, split["id"], user_id),
        )
        member_rows = connection.execute(
            "SELECT id FROM shared_members WHERE shared_expense_id = ? ORDER BY member_number",
            (split["id"],),
        ).fetchall()
        share = round(round(amount * 100) // member_count / 100, 2)
        desired_count = member_count - 1
        member_ids = [member["id"] for member in member_rows]
        for index in range(desired_count):
            if index < len(member_ids):
                connection.execute(
                    "UPDATE shared_members SET member_number = ?, share_amount = ?, status = 'pending', repayment_entry_id = NULL WHERE id = ?",
                    (index + 1, share, member_ids[index]),
                )
            elif action["action_type"] == "repayment_recorded":
                entry = connection.execute(
                    "SELECT * FROM entries WHERE id = ? AND user_id = ? AND is_voided = 1 AND type = 'reimbursement'",
                    (action["entry_id"], user["id"]),
                ).fetchone()
                if not entry:
                    raise HTTPException(status_code=409, detail="This repayment can no longer be redone")
                connection.execute("UPDATE entries SET is_voided = 0 WHERE id = ? AND user_id = ?", (entry["id"], user["id"]))
            else:
                connection.execute(
                    "INSERT INTO shared_members (shared_expense_id, member_number, share_amount) VALUES (?, ?, ?)",
                    (split["id"], index + 1, share),
                )
        for member_id in member_ids[desired_count:]:
            connection.execute("DELETE FROM shared_members WHERE id = ?", (member_id,))
        connection.execute(
            """
            UPDATE entries SET amount = ?, note = ?, entry_date = ?, category = 'Shared expenses'
            WHERE id = ? AND user_id = ?
            """,
            (amount, note, entry_date, entry["id"], user_id),
        )
    else:
        category = state.get("category", entry["category"])
        connection.execute(
            "UPDATE entries SET amount = ?, note = ?, entry_date = ?, category = ? WHERE id = ? AND user_id = ?",
            (amount, note, entry_date, category, entry["id"], user_id),
        )


def undo_member_action(connection: sqlite3.Connection, user_id: int, action: sqlite3.Row) -> None:
    member = connection.execute(
        """
        SELECT m.*, s.entry_id, s.is_voided FROM shared_members m
        JOIN shared_expenses s ON s.id = m.shared_expense_id
        WHERE m.id = ? AND s.user_id = ?
        """,
        (action["target_id"], user_id),
    ).fetchone()
    if not member or member["is_voided"]:
        raise HTTPException(status_code=409, detail="This shared member can no longer be changed")
    previous = json.loads(action["previous_json"] or '{"status":"pending","repayment_entry_id":null}')
    next_state = json.loads(action["next_json"] or "{}")
    if member["status"] != next_state.get("status"):
        raise HTTPException(status_code=409, detail="This shared member has since been changed")
    repayment_id = next_state.get("repayment_entry_id")
    if repayment_id:
        connection.execute(
            "UPDATE entries SET is_voided = 1 WHERE id = ? AND user_id = ?",
            (repayment_id, user_id),
        )
    connection.execute(
        "UPDATE shared_members SET status = ?, repayment_entry_id = ? WHERE id = ?",
        (previous.get("status", "pending"), previous.get("repayment_entry_id"), member["id"]),
    )


@router.post("/undo")
def undo(
    user: dict = Depends(current_user_with_csrf),
    connection: sqlite3.Connection = Depends(get_connection),
) -> dict:
    with connection:
        connection.execute("BEGIN IMMEDIATE")
        action = connection.execute(
            """
            SELECT * FROM action_history WHERE user_id = ? AND is_undone = 0
            ORDER BY id DESC LIMIT 1
            """,
            (user["id"],),
        ).fetchone()
        if not action:
            raise HTTPException(status_code=409, detail="There is nothing to undo")
        if action["target_type"] == "shared_member":
            undo_member_action(connection, user["id"], action)
        else:
            undo_entry_action(connection, user["id"], action)
        connection.execute("UPDATE action_history SET is_undone = 1 WHERE id = ?", (action["id"],))
        record_event(connection, user["id"], "action_undone", {"action_type": action["action_type"]})
    return {"status": "undone", "action_type": action["action_type"]}


def redo_member_action(connection: sqlite3.Connection, user_id: int, action: sqlite3.Row) -> None:
    member = connection.execute(
        """
        SELECT m.*, s.entry_id, s.is_voided FROM shared_members m
        JOIN shared_expenses s ON s.id = m.shared_expense_id
        WHERE m.id = ? AND s.user_id = ?
        """,
        (action["target_id"], user_id),
    ).fetchone()
    if not member or member["is_voided"]:
        raise HTTPException(status_code=409, detail="Restore the shared expense before redoing this payment")
    previous = json.loads(action["previous_json"] or '{"status":"pending","repayment_entry_id":null}')
    next_state = json.loads(action["next_json"] or "{}")
    if member["status"] != previous.get("status"):
        raise HTTPException(status_code=409, detail="This shared member has since been changed")
    repayment_id = next_state.get("repayment_entry_id")
    if repayment_id:
        connection.execute(
            "UPDATE entries SET is_voided = 0 WHERE id = ? AND user_id = ?",
            (repayment_id, user_id),
        )
    connection.execute(
        "UPDATE shared_members SET status = ?, repayment_entry_id = ? WHERE id = ?",
        (next_state["status"], repayment_id, member["id"]),
    )


@router.post("/redo")
def redo(
    user: dict = Depends(current_user_with_csrf),
    connection: sqlite3.Connection = Depends(get_connection),
) -> dict:
    with connection:
        connection.execute("BEGIN IMMEDIATE")
        action = connection.execute(
            """
            SELECT * FROM action_history WHERE user_id = ? AND is_undone = 1
            ORDER BY id ASC LIMIT 1
            """,
            (user["id"],),
        ).fetchone()
        if not action:
            raise HTTPException(status_code=409, detail="There is nothing to redo")
        if action["target_type"] == "shared_member":
            redo_member_action(connection, user["id"], action)
        elif action["action_type"] == "entry_updated":
            entry = connection.execute(
                "SELECT * FROM entries WHERE id = ? AND user_id = ? AND is_voided = 0",
                (action["entry_id"], user["id"]),
            ).fetchone()
            if not entry:
                raise HTTPException(status_code=409, detail="Restore the expense before redoing its edit")
            restore_entry_state(connection, user["id"], entry, json.loads(action["next_json"] or "{}"))
        elif action["action_type"] == "entry_deleted":
            entry = connection.execute(
                "SELECT * FROM entries WHERE id = ? AND user_id = ? AND is_voided = 0",
                (action["entry_id"], user["id"]),
            ).fetchone()
            if not entry:
                raise HTTPException(status_code=409, detail="This expense is already deleted")
            connection.execute("UPDATE entries SET is_voided = 1 WHERE id = ?", (entry["id"],))
            connection.execute("UPDATE shared_expenses SET is_voided = 1 WHERE entry_id = ?", (entry["id"],))
        elif action["action_type"] == "loan_repayment_recorded":
            entry = connection.execute(
                """
                SELECT * FROM entries WHERE id = ? AND user_id = ? AND is_voided = 1
                    AND type = 'expense' AND category = 'Loan repayment'
                """,
                (action["entry_id"], user["id"]),
            ).fetchone()
            if not entry:
                raise HTTPException(status_code=409, detail="This loan repayment can no longer be redone")
            connection.execute("UPDATE entries SET is_voided = 0 WHERE id = ? AND user_id = ?", (entry["id"], user["id"]))
        else:
            entry = connection.execute(
                "SELECT * FROM entries WHERE id = ? AND user_id = ? AND is_voided = 1",
                (action["entry_id"], user["id"]),
            ).fetchone()
            if not entry:
                raise HTTPException(status_code=409, detail="This action can no longer be redone")
            connection.execute("UPDATE entries SET is_voided = 0 WHERE id = ?", (entry["id"],))
            connection.execute("UPDATE shared_expenses SET is_voided = 0 WHERE entry_id = ?", (entry["id"],))
        connection.execute("UPDATE action_history SET is_undone = 0 WHERE id = ?", (action["id"],))
        record_event(connection, user["id"], "action_redone", {"action_type": action["action_type"]})
    return {"status": "redone", "action_type": action["action_type"]}
