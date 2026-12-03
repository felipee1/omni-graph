package main

import (
	"net/http"
	"os"

	"github.com/acme/orders-svc/internal/store"
)

func listOrders(w http.ResponseWriter, r *http.Request) {
	rows := store.New()
	rows.Find(r.URL.Query().Get("customer"))
}

func main() {
	mux := http.NewServeMux()
	mux.HandleFunc("GET /v1/orders", listOrders)
	http.ListenAndServe(os.Getenv("ORDERS_ADDR"), mux)
}
