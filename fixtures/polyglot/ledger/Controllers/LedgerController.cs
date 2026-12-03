using Microsoft.AspNetCore.Mvc;

namespace Acme.Ledger.Controllers;

/// <summary>One booked amount.</summary>
public record Entry(string Id, long AmountCents);

[ApiController]
[Route("v1/ledger")]
public class LedgerController : ControllerBase
{
    private readonly Journal journal = new Journal();

    [HttpGet("{id}")]
    public Entry Get(string id)
    {
        return journal.Lookup(id);
    }
}

public class Journal
{
    public Entry Lookup(string id) => new Entry(id, 0);

    public long Total { get; set; }
}
