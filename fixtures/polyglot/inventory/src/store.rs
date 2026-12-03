/// Stock level of one SKU.
pub struct Stock {
    pub sku: String,
    pub units: u32,
}

pub trait Reserve {
    fn reserve(&mut self, units: u32) -> bool;
}

impl Stock {
    pub fn level(&self) -> u32 {
        self.units
    }
}

impl Reserve for Stock {
    fn reserve(&mut self, units: u32) -> bool {
        self.units >= units
    }
}
