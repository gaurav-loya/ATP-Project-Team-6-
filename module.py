class Config:
    def __init__(self):
        # cache size
        self.capacity_gb = 500
# fetch cost = base latency + size / bandwidth
        self.base_latency = 5          # seconds
        self.bandwidth = 0.5           # GB per second

        # popularity counters (half-lives in minutes)
        self.fast_half_life = 30
        self.slow_half_life = 360

        # spike vs shift
        self.bucket_minutes = 10       # check every 10 minutes
        self.spike_ratio = 3           # elevated if fast rate > 3 x slow rate
        self.min_bucket_requests = 5   # ... and at least 5 requests in that bucket
        self.shift_buckets = 3         # 3 elevated buckets in a row = SHIFT
        self.spike_blend = 0.25        # how much of a jump we believe when not a SHIFT

        # admission (second-hit rule)
        self.min_requests_to_admit = 2
        self.admit_window = 60         # minutes

        # contract protection
        self.protection_minutes = 24 * 60