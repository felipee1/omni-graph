#include "pricing/rates.hpp"

namespace pricing {

double Rates::rate(int grams) const {
  return grams * 0.01;
}

}  // namespace pricing
