"""Schema and simulation constants mirroring Kaggle Olist 8-table schema."""

SEED: int = 42
N_ORDERS: int = 25_000
N_SELLERS: int = 450
N_CUSTOMERS: int = 21_500

SELLER_STATES = ("SP", "MG", "PR", "RJ", "SC", "RS")
CUSTOMER_STATES = ("SP", "RJ", "MG", "BA", "RS", "PR", "PA", "AM", "CE", "PE")
CATEGORIES = ("bed_bath_table", "health_beauty", "sports_leisure", "computers_accessories", "electronics", "furniture_decor")
