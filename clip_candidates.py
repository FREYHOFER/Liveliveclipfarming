"""Generate overlapping clip candidates without API calls or external dependencies."""
import argparse
import json
import math

def candidates(duration, length=30, stride=15):
    if not all(math.isfinite(x) and x > 0 for x in (duration,length,stride)):
        raise ValueError("duration, length and stride must be finite and positive")
    length = min(length, duration)
    last = duration - length
    if last / stride > 10000:
        raise ValueError("too many candidates")
    starts = [i * stride for i in range(int(last / stride) + 1)]
    if not math.isclose(starts[-1], last, abs_tol=1e-8):
        starts.append(last)
    return [{"id": i+1, "start": s, "end": min(s+length,duration), "feedback": None} for i,s in enumerate(starts)]

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("duration", type=float)
    parser.add_argument("--length", type=float, default=30)
    parser.add_argument("--stride", type=float, default=15)
    args = parser.parse_args()
    try:
        print(json.dumps(candidates(args.duration,args.length,args.stride), indent=2))
    except ValueError as exc:
        parser.error(str(exc))
