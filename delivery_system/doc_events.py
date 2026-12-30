# Copyright (c) 2024, primetechbd and contributors
# For license information, please see license.txt
#
# doc_events.py — Frappe document event hooks for delivery_system

import frappe
from frappe import _
from frappe.utils import flt, now_datetime


def cancel_linked_delivery_orders(doc, method=None):
	"""
	Automatically cancel all submitted Delivery Orders linked to a
	Sales Order or Delivery Note when it is cancelled.

	Called via doc_events hook on:
	  - Sales Order.on_cancel
	  - Delivery Note.on_cancel
	"""
	linked_orders = frappe.get_all(
		"Delivery Order",
		filters={
			"reference_doctype": doc.doctype,
			"reference_name": doc.name,
			"docstatus": 1,  # submitted only
		},
		pluck="name",
	)

	for do_name in linked_orders:
		try:
			do_doc = frappe.get_doc("Delivery Order", do_name)
			do_doc.cancel()
			frappe.msgprint(
				_("Delivery Order {0} has been cancelled automatically.").format(
					frappe.utils.get_link_to_form("Delivery Order", do_name)
				),
				alert=True,
				indicator="orange",
			)
		except Exception:
			frappe.log_error(
				frappe.get_traceback(),
				f"cancel_linked_delivery_orders: failed to cancel {do_name}",
			)


def create_clearing_entry_on_invoice_submit(doc, method=None):
	"""
	Automatically create the clearing Payment Entry when a Sales Invoice is
	submitted *after* its linked Delivery Order is already marked delivered.

	Called via doc_events hook on:
	  - Sales Invoice.on_submit
	"""
	if doc.get("is_return") or flt(doc.get("outstanding_amount")) <= 0:
		return

	from delivery_system.accounting import get_accounting_settings, post_clearing_entry

	acc_config = get_accounting_settings(doc.company)
	if not acc_config.get("enabled"):
		return

	do_names = _find_linked_delivered_orders(doc)
	for do_name in do_names:
		try:
			do_doc = frappe.get_doc("Delivery Order", do_name)
			if (
				do_doc.clearing_entry_posted
				or flt(do_doc.cod_amount) <= 0
				or do_doc.delivery_status not in ("delivered", "partial_delivered")
			):
				continue

			pe_name = post_clearing_entry(
				do_doc, auto_create_invoice=False, sales_invoice=doc.name
			)
			if pe_name and pe_name != doc.name:
				frappe.msgprint(
					_(
						"Clearing Payment Entry {0} created automatically for Delivery Order {1}."
					).format(
						frappe.utils.get_link_to_form("Payment Entry", pe_name),
						frappe.utils.get_link_to_form("Delivery Order", do_name),
					),
					alert=True,
					indicator="green",
				)
		except Exception:
			frappe.log_error(
				frappe.get_traceback(),
				f"create_clearing_entry_on_invoice_submit: {doc.name} / {do_name}",
			)


def _find_linked_delivered_orders(sinv_doc) -> list[str]:
	"""Find submitted, delivered, uncleared Delivery Orders linked to a Sales Invoice."""
	conditions = []
	params: dict = {}

	# Direct links to the Sales Invoice
	conditions.append("(reference_doctype = 'Sales Invoice' AND reference_name = %(sinv)s)")
	conditions.append("invoice_reference = %(sinv)s")
	params["sinv"] = sinv_doc.name

	delivery_notes = {
		item.delivery_note for item in (sinv_doc.get("items") or []) if item.get("delivery_note")
	}
	sales_orders = {
		item.sales_order for item in (sinv_doc.get("items") or []) if item.get("sales_order")
	}

	# Also resolve Delivery Notes linked to those Sales Orders
	if sales_orders:
		extra_dns = frappe.get_all(
			"Delivery Note Item",
			filters={"against_sales_order": ["in", list(sales_orders)], "docstatus": 1},
			pluck="parent",
		)
		delivery_notes.update(extra_dns)

	# Also resolve Sales Orders linked to those Delivery Notes
	if delivery_notes:
		extra_sos = frappe.get_all(
			"Delivery Note Item",
			filters={"parent": ["in", list(delivery_notes)], "docstatus": 1},
			pluck="against_sales_order",
		)
		sales_orders.update(so for so in extra_sos if so)

		conditions.append("(reference_doctype = 'Delivery Note' AND reference_name IN %(dns)s)")
		params["dns"] = tuple(delivery_notes)

	if sales_orders:
		conditions.append("(reference_doctype = 'Sales Order' AND reference_name IN %(sos)s)")
		params["sos"] = tuple(sales_orders)

	where_links = " OR ".join(conditions)
	rows = frappe.db.sql(
		f"""
		SELECT name
		FROM `tabDelivery Order`
		WHERE docstatus = 1
		  AND delivery_status IN ('delivered', 'partial_delivered')
		  AND IFNULL(clearing_entry_posted, 0) = 0
		  AND IFNULL(cod_amount, 0) > 0
		  AND ({where_links})
		ORDER BY creation DESC
		""",
		params,
		as_dict=True,
	)
	return [r.name for r in rows]
