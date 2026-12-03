mod store;

use axum::{routing::get, Router};
use crate::store::Stock;

async fn get_stock() -> String {
    let stock = Stock { sku: "a".into(), units: 1 };
    stock.level().to_string()
}

async fn check_order() {
    let mut client = OrdersClient::connect("http://orders:50051").await.unwrap();
    client.get_order(GetOrderRequest::default()).await.unwrap();
}

fn app() -> Router {
    Router::new().route("/v1/stock/{sku}", get(get_stock))
}
