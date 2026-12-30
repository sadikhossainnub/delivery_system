// Copyright (c) 2024, primetechbd and contributors
// For license information, please see license.txt

frappe.ui.form.on("Courier Payout", {
	gross_amount: function (frm) {
		calculate_net_amount(frm);
	},
	delivery_charges_deducted: function (frm) {
		calculate_net_amount(frm);
	},
	handling_charges: function (frm) {
		calculate_net_amount(frm);
	},
});

function calculate_net_amount(frm) {
	const gross = flt(frm.doc.gross_amount);
	const delivery_charges = flt(frm.doc.delivery_charges_deducted);
	const handling = flt(frm.doc.handling_charges);
	const net = gross - delivery_charges - handling;
	frm.set_value("net_amount", net);
}
