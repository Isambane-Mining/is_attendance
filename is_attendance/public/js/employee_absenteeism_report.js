/* global is_attendance */
/* The preview canvas is the PNG source. Height-based pages also fit on A4. */
frappe.provide("is_attendance");
is_attendance.render_absenteeism = function (report, generatedOn) {
	const width = 1200,
		pageHeight = 1600,
		padding = 20,
		lineHeight = 27;
	const stamp = String(generatedOn).match(/^(\d{4})-(\d{2})-(\d{2})[ T](\d{2}:\d{2})/);
	const generatedLabel = stamp ? `${stamp[3]}/${stamp[2]}/${stamp[1]} ${stamp[4]}` : String(generatedOn);
	const measure = document.createElement("canvas").getContext("2d");
	function wrap(value, available, font = "21px Arial") {
		measure.font = font;
		const lines = [];
		// Treat line breaks as whitespace so pasted remarks remain compact.
		for (const paragraph of [String(value || "").trim()]) {
			let line = "";
			for (const word of paragraph.split(/\s+/)) {
				if (line && measure.measureText(line + " " + word).width <= available) {
					line += " " + word;
				} else {
					if (line) lines.push(line);
					line = "";
					for (const char of word) {
						if (line && measure.measureText(line + char).width > available) {
							lines.push(line);
							line = "";
						}
						line += char;
					}
				}
			}
			lines.push(line);
		}
		return lines;
	}
	const operational = Array.isArray(report.operator_availability) && (report.operator_availability.length > 0 || !report.legacy_absence_record);
    const availability = report.operator_availability || [];
    const allocations = report.multi_skilled_allocations || [];
    const multiSummary = report.multi_skilled_available
        ? "MULTI-SKILLED: " + report.multi_skilled_available + " AVAILABLE · " + allocations.length
          + " ALLOCATED · " + report.multi_skilled_unallocated + " UNALLOCATED"
        : "";
    const totalOperators = report.total_operators_available
        ?? availability.reduce((sum, row) => sum + Number(row.operator_count || 0), 0);
    const availabilityHeight = operational ? 54 + (availability.length || 1) * 36 + 44 + (multiSummary ? 40 : 0) : 0;
    const columns = operational
        ? [{label:"EMPLOYEE",x:0,width:420}, {label:"ASSET CATEGORY",x:420,width:300}, {label:"ABSENCE TYPE",x:720,width:240}, {label:"LEAVE VERIFIED",x:960,width:240}]
        : [{label:"EMPLOYEE",x:0,width:380}, {label:"ABSENCE TYPE",x:380,width:340}, {label:"REMARKS",x:720,width:480}];
    const allocationColumns = [
        {label:"MULTI-SKILLED EMPLOYEE",x:0,width:650},
        {label:"ALLOCATED TO",x:650,width:550},
    ];
    const supervisor = wrap("SUPERVISOR: " + (report.supervisor_name || "—"), 560);
	const controller = wrap("CONTROLLER: " + (report.controller_name || "—"), 560);
	const peopleHeight = Math.max(supervisor.length, controller.length) * lineHeight + 32;
	const siteLines = wrap(String(report.site).toUpperCase(), 1120, "bold 26px Arial");
	const siteHeight = Math.max(56, siteLines.length * lineHeight + 24);
	const ownerLines = wrap("Captured by: " + report.captured_by, 600);
	const footerHeight = Math.max(operational ? 100 : 70, ownerLines.length * lineHeight + 24);
	const headerHeight = 80 + 62 + siteHeight + 56 + 56 + peopleHeight + availabilityHeight + 70 + 54;
	const contentHeight = pageHeight - headerHeight - footerHeight - (allocations.length ? 54 : 0);
	const pages = [[]];
	let remaining = contentHeight;
	const nextPage = () => {
		pages.push([]);
		remaining = contentHeight;
	};
	for (const employee of report.absent_employees) {
		const name = employee.employee_name || employee.employee;
		const values = operational ? [name, ({FEL:"Front End Loader", "Diesel Bowsers":"Diesel Bowser"})[employee.asset_category] || employee.asset_category || "—", employee.absence_type, employee.leave_application_verified ? "Verified" : "Not verified"] : [name, employee.absence_type, employee.remarks];
        const cells = values.map((value, i) => wrap(value, columns[i].width - padding * 2));
		const count = Math.max(...cells.map((c) => c.length));
		let offset = 0;
		while (offset < count) {
			const repeatedName = offset ? wrap(name + " (continued)", columns[0].width - padding * 2) : cells[0];
			let available = Math.floor((remaining - 24) / lineHeight);
			if (available < Math.max(1, repeatedName.length)) {
				nextPage();
				available = Math.floor((remaining - 24) / lineHeight);
			}
			const take = Math.min(count - offset, available);
			const part = cells.map((c) => c.slice(offset, offset + take));
			if (offset) {
				part[0] = repeatedName;
				if (!part[1].length) part[1] = cells[1];
			}
			const height = Math.max(...part.map((c) => c.length)) * lineHeight + 24;
			pages[pages.length - 1].push({ cells: part, height, employee });
			remaining -= height;
			offset += take;
		}
	}
    for (const allocation of allocations) {
        const cells = [allocation.employee_name || allocation.employee, allocation.allocated_to]
            .map((value, i) => wrap(value, allocationColumns[i].width - padding * 2));
        const count = Math.max(...cells.map(c => c.length));
        for (let offset = 0; offset < count;) {
            let capacity = Math.floor((remaining - 24) / lineHeight);
            if (capacity < 1) {
                nextPage();
                capacity = Math.floor((remaining - 24) / lineHeight);
            }
            const take = Math.min(capacity, count - offset);
            const part = cells.map(c => c.slice(offset, offset + take));
            const height = Math.max(...part.map(c => c.length)) * lineHeight + 24;
            pages[pages.length - 1].push({cells: part, height, allocation});
            remaining -= height;
            offset += take;
        }
    }
	return pages.map((rows, page) => {
		const height = headerHeight + rows.reduce((sum, row) => sum + row.height, 0) + footerHeight + (rows.some(r => r.allocation) ? 54 : 0);
		const canvas = document.createElement("canvas");
		canvas.width = width * 1.5;
		canvas.height = height * 1.5;
		canvas.setAttribute("role", "img");
		canvas.setAttribute(
			"aria-label",
			`${report.site}, ${report.date}, ${report.shift} shift. Total absent: ${
				report.total_absent
			}. ${rows
				.map(
					({ employee: r, allocation }) =>
                        allocation ? (allocation.employee_name || allocation.employee) + ": allocated to " + allocation.allocated_to : `${r.employee_name || r.employee}: ${r.absence_type}. ${r.asset_category || ""} ${r.leave_application_verified ? "Verified" : "Not verified"}. ${r.remarks || ""}`
				)
				.join("; ")}. ${availability.map(r => `${r.asset_category}: ${r.operator_count}`).join("; ")}`
		);
		const ctx = canvas.getContext("2d");
		ctx.scale(1.5, 1.5);
		ctx.fillStyle = "#fff";
		ctx.fillRect(0, 0, width, height);
		let y = 0;
		function band(text, h, bg, fg, size = 28) {
			ctx.fillStyle = bg;
			ctx.fillRect(0, y, width, h);
			ctx.fillStyle = fg;
			ctx.font = `bold ${size}px Arial`;
			ctx.textAlign = "center";
			ctx.fillText(text, width / 2, y + h / 2 + size * 0.35);
			y += h;
		}
		function textLines(lines, x, top) {
			ctx.fillStyle = "#111";
			ctx.font = "21px Arial";
			ctx.textAlign = "left";
			lines.forEach((line, i) => ctx.fillText(line, x, top + i * lineHeight));
		}
		band("ISAMBANE", 80, "#1d4770", "#fff", 48);
		band(operational ? "EMPLOYEE ABSENCE REPORT" : "EMPLOYEE ABSENTEEISM REPORT", 62, "#d5eaf5", "#111", 30);
		ctx.fillStyle = "#bce59a";
		ctx.fillRect(0, y, width, siteHeight);
		ctx.fillStyle = "#111";
		ctx.font = "bold 26px Arial";
		ctx.textAlign = "center";
		siteLines.forEach((line, i) => ctx.fillText(line, width / 2, y + 34 + i * lineHeight));
		y += siteHeight;
		const date = new Date(report.date + "T12:00:00")
			.toLocaleDateString("en-ZA", { day: "2-digit", month: "long", year: "numeric" })
			.toUpperCase();
		band(date, 56, "#fff", "#111", 25);
		band(report.shift.toUpperCase() + " SHIFT", 56, "#deedf4", "#111", 26);
		textLines(supervisor, padding, y + 32);
		textLines(controller, 600 + padding, y + 32);
		ctx.strokeStyle = "#81909c";
		ctx.strokeRect(0, y, 600, peopleHeight);
		ctx.strokeRect(600, y, 600, peopleHeight);
		y += peopleHeight;
		if (operational) {
            band("OPERATOR AVAILABILITY", 54, "#1d4770", "#fff", 25);
            const list = availability.length ? availability : [{asset_category:"Operator totals not captured", operator_count:"—"}];
            for (const row of list) {
                ctx.fillStyle = "#fff"; ctx.fillRect(0, y, width, 36);
                ctx.strokeStyle = "#81909c"; ctx.strokeRect(0, y, width, 36);
                textLines([row.asset_category], padding, y + 26);
                ctx.textAlign = "right"; ctx.fillText(String(row.operator_count), width-padding, y+26); y += 36;
            }
            if (multiSummary) band(multiSummary, 40, "#fff", "#111", 22);
            band("TOTAL OPERATORS AVAILABLE: " + totalOperators, 44, "#deedf4", "#111", 24);
        }
        band("TOTAL ABSENT: " + report.total_absent, 70, "#daf1c9", "#072f00", 32);
		ctx.fillStyle = "#1d4770";
		ctx.fillRect(0, y, width, 54);
		ctx.fillStyle = "#fff";
		ctx.font = "bold 23px Arial";
		ctx.textAlign = "left";
        columns.forEach(col => ctx.fillText(col.label, col.x + padding, y + 35));
		y += 54;
        let allocationHeadingDrawn = false;
		rows.forEach(({ cells, height: h, allocation }, i) => {
            const rowColumns = allocation ? allocationColumns : columns;
            if (allocation && !allocationHeadingDrawn) {
                ctx.fillStyle = "#1d4770";
                ctx.fillRect(0, y, width, 54);
                ctx.fillStyle = "#fff";
                ctx.font = "bold 23px Arial";
                ctx.textAlign = "left";
                rowColumns.forEach(col => ctx.fillText(col.label, col.x + padding, y + 35));
                y += 54;
                allocationHeadingDrawn = true;
            }
			cells.forEach((lines, col) => {
				const x = rowColumns[col].x;
				ctx.fillStyle = i % 2 ? "#f4f7fa" : "#fff";
				ctx.fillRect(x, y, rowColumns[col].width, h);
				textLines(lines, x + padding, y + 32);
				ctx.strokeStyle = "#81909c";
				ctx.strokeRect(x, y, rowColumns[col].width, h);
			});
			y += h;
		});
		ctx.fillStyle = "#eef0f2";
		ctx.fillRect(0, y, width, footerHeight);
		textLines(ownerLines, padding, y + 32);
		ctx.font = "18px Arial";
		ctx.textAlign = "right";
		ctx.fillStyle = "#111";
		ctx.fillText("Generated: " + generatedLabel, width - padding, y + 28);
		if (operational) ctx.fillText("Submitted: " + (report.submitted_on || "Draft"), width - padding, y + 54);
        ctx.fillText(`${report.name} · Page ${page + 1}/${pages.length}`, width - padding, y + (operational ? 80 : 54));
		ctx.strokeStyle = "#81909c";
		ctx.strokeRect(0, 0, width, height);
		return canvas;
	});
};
