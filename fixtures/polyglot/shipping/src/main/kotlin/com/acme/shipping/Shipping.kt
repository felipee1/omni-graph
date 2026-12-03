package com.acme.shipping

import acme.orders.v1.OrdersGrpcKt
import io.grpc.ManagedChannel
import io.ktor.server.application.Application
import io.ktor.server.routing.get
import io.ktor.server.routing.routing

/** One parcel on its way to a customer. */
data class Shipment(val id: String, val weightGrams: Int)

object Rates {
    fun price(shipment: Shipment): Long = shipment.weightGrams * 3L
}

fun String.slug(): String = lowercase().replace(" ", "-")

fun Application.module() {
    routing {
        get("/v1/shipments/{id}") {
            Rates.price(Shipment("s1", 10))
        }
    }
}

class OrdersCanceller(private val channel: ManagedChannel) {
    suspend fun cancel(id: String) {
        val stub = OrdersGrpcKt.OrdersCoroutineStub(channel)
        stub.cancelOrder(null)
    }
}
