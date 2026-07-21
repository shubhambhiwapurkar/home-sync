class ExpFilter:
    def __init__(self, val=0.0, alpha_decay=0.5, alpha_rise=0.5):
        self.val = val
        self.alpha_decay = alpha_decay
        self.alpha_rise = alpha_rise
    def update(self, val):
        import numpy as np
        val = np.array(val)
        if self.val is None or (isinstance(self.val, float) and self.val == 0.0 and val.size > 1):
            self.val = val
            return self.val
        
        # Element-wise check
        mask = val > self.val
        self.val = np.where(mask,
                            self.alpha_rise * self.val + (1 - self.alpha_rise) * val,
                            self.alpha_decay * self.val + (1 - self.alpha_decay) * val)
        return self.val
