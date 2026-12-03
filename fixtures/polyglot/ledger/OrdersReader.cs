using System.Threading.Tasks;
using Acme.Orders.V1;
using Grpc.Net.Client;

namespace Acme.Ledger;

public class OrdersReader
{
    public async Task<Order> Read(GrpcChannel channel, string id)
    {
        var client = new Orders.OrdersClient(channel);
        return await client.GetOrderAsync(new GetOrderRequest { OrderId = id });
    }
}
