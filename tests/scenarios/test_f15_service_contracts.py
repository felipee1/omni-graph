
import pytest

from tests.conftest import MODELS, Env

SHOP = {
    "pb/demo.proto": """syntax = "proto3";
package shop;
service CartService {
  rpc GetCart(GetCartRequest) returns (Cart) {}
  rpc EmptyCart(EmptyCartRequest) returns (Empty) {}
}
service ProductCatalogService {
  rpc GetProduct(GetProductRequest) returns (Product) {}
  rpc ListProducts(Empty) returns (ListProductsResponse) {}
}
service ShippingService {
  rpc ShipOrder(ShipOrderRequest) returns (ShipOrderResponse) {}
}
""",
    "cart/CartService.cs": """namespace Cart.Services;

public class CartService : Shop.CartService.CartServiceBase
{
    public override async Task<Cart> GetCart(GetCartRequest request, ServerCallContext context)
    {
        return await store.Load(request.UserId);
    }

    public override async Task<Empty> EmptyCart(EmptyCartRequest request, ServerCallContext context)
    {
        return await store.Clear(request.UserId);
    }
}
""",
    "catalog/main.go": """package main

import pb "example.com/shop/catalog/genproto"

type productCatalog struct {
	pb.UnimplementedProductCatalogServiceServer
}

func (p *productCatalog) GetProduct(ctx context.Context, req *pb.GetProductRequest) (*pb.Product, error) {
	return lookup(req.Id), nil
}

func (p *productCatalog) ListProducts(ctx context.Context, req *pb.Empty) (*pb.ListProductsResponse, error) {
	return all(), nil
}
""",
    "checkout/kafka/producer.go": """package kafka

import "os"

var (
	Topic = getTopic()
)

func getTopic() string {
	if topic := os.Getenv("KAFKA_TOPIC"); topic != "" {
		return topic
	}
	return "orders"
}
""",
    "checkout/main.go": """package main

import (
	"fmt"
	"net/http"

	pb "example.com/shop/checkout/genproto"
	"example.com/shop/checkout/kafka"
)

type checkout struct {
	cartSvcClient           pb.CartServiceClient
	productCatalogSvcClient pb.ProductCatalogServiceClient
	shippingSvcAddr         string
}

func main() {
	svc := new(checkout)
	svc.cartSvcClient = pb.NewCartServiceClient(conn)
	svc.productCatalogSvcClient = pb.NewProductCatalogServiceClient(conn)
	unused := pb.NewShippingServiceClient(conn)
}

func (cs *checkout) PlaceOrder(ctx context.Context) error {
	cs.shipOrder(ctx)
	return cs.sendToPostProcessor(ctx)
}

func (cs *checkout) getUserCart(ctx context.Context, userID string) (*pb.Cart, error) {
	return cs.cartSvcClient.GetCart(ctx, &pb.GetCartRequest{UserId: userID})
}

func (cs *checkout) prepOrderItems(ctx context.Context, id string) (*pb.Product, error) {
	return cs.productCatalogSvcClient.GetProduct(ctx, &pb.GetProductRequest{Id: id})
}

func (cs *checkout) quoteShipping(ctx context.Context) error {
	req, err := http.NewRequestWithContext(ctx, "POST", cs.shippingSvcAddr+"/get-quote", nil)
	return send(req, err)
}

func (cs *checkout) shipOrder(ctx context.Context) error {
	req, err := http.NewRequestWithContext(ctx, "POST", cs.shippingSvcAddr+"/ship-order", nil)
	return send(req, err)
}

func (cs *checkout) sendToPostProcessor(ctx context.Context) error {
	msg := sarama.ProducerMessage{
		Topic: kafka.Topic,
		Value: sarama.ByteEncoder(payload),
	}
	cs.producer.Input() <- &msg
	return nil
}

func createProducerSpan(msg *sarama.ProducerMessage) string {
	return fmt.Sprintf("%s publish", msg.Topic)
}
""",
    "shipping/src/service.rs": """#[post("/get-quote")]
pub async fn get_quote(body: Json<Quote>) -> HttpResponse {
    HttpResponse::Ok().json(price(&body))
}
""",
    "web/Cart.gateway.ts": """import { ChannelCredentials } from '@grpc/grpc-js';
import { CartServiceClient } from '../protos/demo';

const { CART_ADDR = '' } = process.env;

const client = new CartServiceClient(CART_ADDR, ChannelCredentials.createInsecure());

const CartGateway = () => ({
  getCart(userId: string) {
    return new Promise((resolve, reject) => client.getCart({ userId }, (error, response) => (error ? reject(error) : resolve(response))));
  },
});

export default CartGateway;
""",
    "recommender/server.py": """import grpc

import demo_pb2
import demo_pb2_grpc


def get_product_list(request_product_ids):
    response = product_catalog_stub.ListProducts(demo_pb2.Empty())
    return [p.id for p in response.products if p.id not in request_product_ids]


if __name__ == "__main__":
    channel = grpc.insecure_channel("catalog:3550")
    product_catalog_stub = demo_pb2_grpc.ProductCatalogServiceStub(channel)
""",
    "accounting/Consumer.cs": """namespace Accounting;

public class Consumer : BackgroundService
{
    private static readonly string TopicName = Environment.GetEnvironmentVariable("KAFKA_TOPIC") ?? "orders";
    private readonly IConsumer<string, byte[]> _consumer;

    public Consumer(ILogger<Consumer> logger)
    {
        _consumer = BuildConsumer(servers);
        _consumer.Subscribe(TopicName);
    }
}

public class Notifier
{
    public void Register(Bus bus, string handlerName)
    {
        bus.Subscribe(handlerName);
    }
}
""",
    "fraud/main.kt": """package fraud

import org.apache.kafka.clients.consumer.KafkaConsumer

val topic: String = System.getenv("KAFKA_TOPIC") ?: "orders"

fun main() {
    val consumer = KafkaConsumer<String, ByteArray>(props).apply {
        subscribe(listOf(topic))
    }
    helper(consumer)
}

@Service
class OrderListener(private val repo: Repo) : Listener() {
    fun onOrder(order: Order) {
        repo.save(order)
        helper(order)
    }

    companion object {
        fun create(): OrderListener = OrderListener(Repo())
    }
}

object Registry {
    fun lookup(name: String): Int = name.length
}

fun helper(value: Any) {
    println(value)
}
""",
}
GET_CART, GET_PRODUCT = "grpc:shop.CartService/GetCart", "grpc:shop.ProductCatalogService/GetProduct"
LIST_PRODUCTS, SHIP_ORDER = "grpc:shop.ProductCatalogService/ListProducts", "grpc:shop.ShippingService/ShipOrder"


@pytest.fixture(scope="module")
def shop(tmp_path_factory: pytest.TempPathFactory) -> Env:
    base = tmp_path_factory.mktemp("shop")
    for path, text in SHOP.items():
        target = base / "repos" / "shop" / path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(text, encoding="utf-8")
    (base / "home").mkdir()
    (base / "home" / "config.toml").write_text(f'profile = "en"\nmodels_dir = "{MODELS.as_posix()}"\n', encoding="utf-8")
    env = Env(base)
    env.service.add([base / "repos" / "shop"], "shop")
    return env


def links(env: Env, family: str) -> set[tuple[str, str, str]]:
    return {(r[0], r[1], r[2]) for r in env.sql(
        "SELECT s.canonical_key, e.predicate, d.canonical_key FROM edges e JOIN nodes s ON s.id = e.src JOIN nodes d ON d.id = e.dst"
        " WHERE d.kind = 'contract' AND d.canonical_key LIKE ? AND e.state = 'active' AND e.predicate != 'specifies'", f"{family}:%", env="shop")}


def impacted(env: Env, target: str) -> set[str]:
    found = env.call("omni_impact", workspace="shop", target=target, depth=1)
    return {item["key"] for items in found["known"].values() for item in items}


def test_UC40_grpc_clients_link_through_their_own_stub_in_go_typescript_and_python(shop: Env) -> None:
    consumed = {(src, dst) for src, predicate, dst in links(shop, "grpc") if predicate == "consumes"}
    assert consumed == {("shop:checkout/main.go#checkout.getUserCart", GET_CART), ("shop:checkout/main.go#checkout.prepOrderItems", GET_PRODUCT),
                        ("shop:web/Cart.gateway.ts#CartGateway", GET_CART), ("shop:recommender/server.py#get_product_list", LIST_PRODUCTS)}
    assert ("shop:cart/CartService.cs#CartService.GetCart", "exposes", GET_CART) in links(shop, "grpc")
    assert not any(dst == SHIP_ORDER for _, _, dst in links(shop, "grpc"))


def test_UC40_kafka_producer_and_consumers_link_across_go_csharp_and_kotlin(shop: Env) -> None:
    assert links(shop, "kafka") == {("shop:checkout/main.go#checkout.sendToPostProcessor", "produces", "kafka:orders"),
                                    ("shop:accounting/Consumer.cs#Consumer.Consumer", "consumes", "kafka:orders"),
                                    ("shop:fraud/main.kt#main", "consumes", "kafka:orders")}


def test_UC40_impact_on_a_contract_returns_its_providers_and_consumers(shop: Env) -> None:
    assert impacted(shop, GET_CART) == {"shop:cart/CartService.cs#CartService.GetCart", "shop:checkout/main.go#checkout.getUserCart",
                                        "shop:web/Cart.gateway.ts#CartGateway"}
    assert impacted(shop, "http:POST:/get-quote") == {"shop:shipping/src/service.rs#get_quote", "shop:checkout/main.go#checkout.quoteShipping"}
    assert impacted(shop, "kafka:orders") == {"shop:checkout/main.go#checkout.sendToPostProcessor", "shop:accounting/Consumer.cs#Consumer.Consumer",
                                              "shop:fraud/main.kt#main"}


def test_UC40_kotlin_classes_objects_companions_and_functions_extract(shop: Env) -> None:
    keys = {r[0] for r in shop.sql("SELECT canonical_key FROM nodes WHERE kind = 'symbol' AND state = 'active'"
                                   " AND canonical_key LIKE 'shop:fraud/%'", env="shop")}
    assert {f"shop:fraud/main.kt#{name}" for name in ("main", "helper", "OrderListener", "OrderListener.onOrder", "OrderListener.create",
                                                       "Registry", "Registry.lookup")} <= keys
    calls = {(r[0], r[1]) for r in shop.sql("SELECT s.canonical_key, d.canonical_key FROM edges e JOIN nodes s ON s.id = e.src"
                                            " JOIN nodes d ON d.id = e.dst WHERE e.predicate = 'calls' AND s.canonical_key LIKE 'shop:fraud/%'",
                                            env="shop")}
    assert ("shop:fraud/main.kt#OrderListener.onOrder", "shop:fraud/main.kt#helper") in calls
