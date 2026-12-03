#pragma once

namespace pricing {

// Rates converts weights into prices.
class Rates {
 public:
  double rate(int grams) const;
};

}  // namespace pricing
