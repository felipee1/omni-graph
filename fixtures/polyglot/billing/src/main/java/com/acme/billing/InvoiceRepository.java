package com.acme.billing;

import java.util.HashMap;
import java.util.Map;

/** Keeps invoices in memory. */
public class InvoiceRepository {
    private final Map<String, Invoice> rows = new HashMap<>();

    public Invoice find(String id) {
        return rows.get(id);
    }

    public record Invoice(String id, long totalCents) {}
}
