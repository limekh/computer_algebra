from cache import PrecomputationCache
from exponentiation import Exponentiation
from montgomery import MontgomeryContext
from random import Random
from statistics import median
from time import perf_counter_ns


def generate_cases(count=15, bits=1024, seed=42):
    rng = Random(seed)
    high_bit = 1 << (bits - 1)

    for _ in range(count):
        modulus = rng.getrandbits(bits) | high_bit | 1
        base = rng.randrange(2, modulus)
        exponent = rng.getrandbits(bits) | high_bit
        yield base, exponent, modulus

def benchmark_case(base, exponent, modulus):
    rows = []
    algorithm = Exponentiation()

    def record(method, window, cache_mode, result, total_ns, stats,
               table_ns=None, execution_ns=None):
        rows.append({
            "method": method,
            "window": window,
            "cache": cache_mode,
            "result": result,
            "total_ns": total_ns,
            "table_ns": table_ns,
            "execution_ns": execution_ns,
            "squarings": stats.squarings,
            "multiplications": stats.multiplications,
            "redc": stats.redc,
        })

    start = perf_counter_ns()
    expected = algorithm.binary_left_to_right(base, exponent, modulus)
    elapsed = perf_counter_ns() - start
    record("binary", None, None, expected, elapsed, algorithm.stats)

    start = perf_counter_ns()
    context = MontgomeryContext(modulus)
    result = context.pow_montgomery(base, exponent)
    elapsed = perf_counter_ns() - start
    record("montgomery", None, None, result, elapsed, context.stats)

    for method in (algorithm.q_ary, algorithm.sliding_window):
        for width in (2, 4, 6):
            for cache_mode in ("cold", "warm"):
                cache = PrecomputationCache()

                if cache_mode == "warm":
                    method(base, exponent ^ 2, modulus, width, cache=cache)

                start = perf_counter_ns()
                result = method(base, exponent, modulus, width, cache=cache)
                elapsed = perf_counter_ns() - start

                record(method.__name__, width, cache_mode, result, elapsed,
                       algorithm.stats, algorithm.precomputation_ns,
                       algorithm.execution_ns)

                expected_hits = 1 if cache_mode == "warm" else 0
                if cache.cache_hits != expected_hits or cache.cache_misses != 1:
                    raise AssertionError(
                        f"Неожиданная статистика кэша: "
                        f"{method.__name__}, окно {width}, {cache_mode}"
                    )

    for row in rows:
        if row["result"] != expected:
            raise AssertionError(f"Расхождение результатов: {row['method']}")

    return rows

def main():
    groups = {}
    for base, exponent, modulus in generate_cases():
        for row in benchmark_case(base, exponent, modulus):
            key = (row["method"], row["window"], row["cache"])
            groups.setdefault(key, []).append(row)

    print("Время в мс. По каждой группе приведены медианы и максимум полного времени.")
    print(f"{'Метод':15} {'Окно':>4} {'Кэш':>5} {'Таблица':>9} {'Цикл':>9} "
          f"{'Всего':>9} {'Макс.':>9} {'Квадр.':>7} {'Умнож.':>7} {'REDC':>5}")

    def phase_ms(rows, field):
        if rows[0][field] is None:
            return "—"
        return f"{median(row[field] for row in rows) / 1_000_000:.3f}"

    limit_ns = 500_000_000
    requests = 0
    over_limit = 0

    for (method, window, cache_mode), rows in groups.items():
        times = [row["total_ns"] for row in rows]
        requests += len(times)
        over_limit += sum(t > limit_ns for t in times)

        print(f"{method:15} {window or '—':>4} {cache_mode or '—':>5} "
              f"{phase_ms(rows, 'table_ns'):>9} {phase_ms(rows, 'execution_ns'):>9} "
              f"{median(times) / 1_000_000:9.3f} {max(times) / 1_000_000:9.3f} "
              f"{median(r['squarings'] for r in rows):7g} "
              f"{median(r['multiplications'] for r in rows):7g} "
              f"{median(r['redc'] for r in rows):5g}")

    print(f"Всего запросов: {requests}. Дольше 500 мс: {over_limit}.")


if __name__ == "__main__":
    main()