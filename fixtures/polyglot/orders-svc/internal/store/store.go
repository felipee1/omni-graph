package store

// Order is one row of the order book.
type Order struct {
	ID         string
	TotalCents int64
}

// Finder looks orders up.
type Finder interface {
	Find(id string) (Order, error)
}

// Store keeps orders in memory.
type Store struct {
	rows map[string]Order
}

// New builds an empty store.
func New() *Store {
	return &Store{rows: map[string]Order{}}
}

// Find returns the order with the given id.
func (s *Store) Find(id string) (Order, error) {
	return s.rows[id], nil
}
