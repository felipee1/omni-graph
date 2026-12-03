package com.acme.billing;

import acme.orders.v1.OrdersGrpc;
import io.grpc.ManagedChannel;
import org.springframework.web.client.RestTemplate;

public class OrdersGateway {
    private final String ordersUrl = System.getenv("ORDERS_URL");
    private final RestTemplate http = new RestTemplate();

    public Object order(ManagedChannel channel, String id) {
        OrdersGrpc.OrdersBlockingStub stub = OrdersGrpc.newBlockingStub(channel);
        stub.withDeadlineAfter(5, java.util.concurrent.TimeUnit.SECONDS);
        return stub.getOrder(null);
    }

    public String orders() {
        return http.getForObject(ordersUrl + "/v1/orders", String.class);
    }

    public String archive() {
        return http.getForObject(ordersUrl + "/v1/orders/archive", String.class);
    }
}
