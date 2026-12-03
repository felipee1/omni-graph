#include <grpcpp/grpcpp.h>

#include "orders.grpc.pb.h"
#include "pricing/rates.hpp"

class CancelService final : public acme::orders::v1::Orders::Service {
 public:
  grpc::Status CancelOrder(grpc::ServerContext* context, const CancelOrderRequest* request, Order* reply) override {
    pricing::Rates rates;
    rates.rate(1);
    return grpc::Status::OK;
  }
};
