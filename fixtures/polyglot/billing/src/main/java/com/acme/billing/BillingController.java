package com.acme.billing;

import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PathVariable;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RestController;

@RestController
@RequestMapping("/v1/invoices")
public class BillingController {
    private final InvoiceRepository repository = new InvoiceRepository();

    /** Reads one invoice. */
    @GetMapping("/{id}")
    public InvoiceRepository.Invoice getInvoice(@PathVariable String id) {
        return repository.find(id);
    }

    @PostMapping
    public void createInvoice(InvoiceRepository.Invoice invoice) {
        audit(invoice.id());
    }

    private void audit(String id) {
        System.out.println(id);
    }
}
