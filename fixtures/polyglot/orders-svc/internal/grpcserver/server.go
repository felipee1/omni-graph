package grpcserver

import (
	"context"

	pb "github.com/acme/orders-svc/gen/orders/v1"
	"github.com/acme/orders-svc/internal/store"
)

type server struct {
	pb.UnimplementedOrdersServer
	db *store.Store
}

// GetOrder serves the GetOrder rpc.
func (s *server) GetOrder(ctx context.Context, req *pb.GetOrderRequest) (*pb.Order, error) {
	row, err := s.db.Find(req.OrderId)
	return &pb.Order{OrderId: row.ID, TotalCents: row.TotalCents}, err
}

func (s *server) audit(id string) string {
	return "audit:" + id
}
