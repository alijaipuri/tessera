// Tessera native limit order book: price-time priority, O(1) add/cancel/execute.
//
// * Price levels live in flat arrays indexed by tick offset from a base price
//   (crypto/equity books cluster near the touch, so a bounded window is cheap and
//   cache-friendly); the best price is tracked incrementally and rescanned only
//   when its level empties.
// * Orders are an intrusive doubly linked FIFO per level, stored in a pool and
//   located by id through an open-addressing hash map (no allocation on the hot path).
// * Exposed with extern "C" so Python can drive it with ctypes. `pb_replay` runs a
//   whole op stream inside C++ and timestamps every op with steady_clock, so the
//   reported ns/op excludes Python call overhead.
#include <chrono>
#include <cstdint>
#include <cstdlib>
#include <cstring>
#include <vector>

namespace {

constexpr int32_t NIL = -1;

struct Order { int64_t id; int64_t qty; int32_t level; int32_t prev, next; int8_t side; };
struct Level { int64_t qty; int32_t head, tail; int32_t count; };

// id -> pool index. Linear probing with tombstones; ids must be > 0 (0 = empty, -1 = tombstone).
// Rehashes in place when live + tombstone slots pass 70% so probes stay short and always terminate.
struct Map {
    std::vector<int64_t> keys; std::vector<int32_t> vals; uint64_t mask; size_t used = 0, live = 0;
    explicit Map(size_t cap) { size_t n = 1; while (n < cap * 2) n <<= 1; keys.assign(n, 0); vals.assign(n, NIL); mask = n - 1; }
    static uint64_t h(int64_t k) { uint64_t x = (uint64_t)k * 0x9E3779B97F4A7C15ull; return x ^ (x >> 29); }
    void put(int64_t k, int32_t v) {
        if ((used + 1) * 10 > keys.size() * 7) rehash(live * 2 + 16 > keys.size() * 7 / 10 ? keys.size() * 2 : keys.size());
        uint64_t i = h(k) & mask;
        while (keys[i] != 0 && keys[i] != k) i = (i + 1) & mask;   // new ids only: skip tombstones, use an empty slot
        if (keys[i] == 0) used++;
        keys[i] = k; vals[i] = v; live++;
    }
    int32_t get(int64_t k) const { uint64_t i = h(k) & mask; while (keys[i] != 0) { if (keys[i] == k) return vals[i]; i = (i + 1) & mask; } return NIL; }
    void del(int64_t k) { uint64_t i = h(k) & mask; while (keys[i] != 0) { if (keys[i] == k) { keys[i] = -1; vals[i] = NIL; live--; return; } i = (i + 1) & mask; } }
    void rehash(size_t n) {
        std::vector<int64_t> ok = std::move(keys); std::vector<int32_t> ov = std::move(vals);
        keys.assign(n, 0); vals.assign(n, NIL); mask = n - 1; used = live = 0;
        for (size_t j = 0; j < ok.size(); ++j) if (ok[j] > 0) { uint64_t i = h(ok[j]) & mask; while (keys[i] != 0) i = (i + 1) & mask; keys[i] = ok[j]; vals[i] = ov[j]; used++; live++; }
    }
};

struct Book {
    int64_t base; int32_t nlev;
    std::vector<Level> lv[2];        // 0 = bid, 1 = ask
    int32_t best[2];                 // level index or NIL
    std::vector<Order> pool; std::vector<int32_t> freelist; Map map;
    Book(int64_t base_px, int32_t n, size_t cap) : base(base_px), nlev(n), map(cap) {
        for (int s = 0; s < 2; ++s) { lv[s].assign(n, Level{0, NIL, NIL, 0}); best[s] = NIL; }
        pool.reserve(cap); freelist.reserve(cap);
    }
    void rescan(int s) {             // only when the best level emptied
        int32_t b = best[s];
        if (s == 0) { for (int32_t i = b; i >= 0; --i) if (lv[0][i].count) { best[0] = i; return; } }
        else { for (int32_t i = b; i < nlev; ++i) if (lv[1][i].count) { best[1] = i; return; } }
        best[s] = NIL;
    }
    int add(int64_t id, int side, int64_t px, int64_t qty) {
        int32_t li = (int32_t)(px - base);
        if (li < 0 || li >= nlev || qty <= 0) return -1;
        int32_t oi;
        if (!freelist.empty()) { oi = freelist.back(); freelist.pop_back(); } else { oi = (int32_t)pool.size(); pool.push_back({}); }
        Level &L = lv[side][li];
        pool[oi] = Order{id, qty, li, L.tail, NIL, (int8_t)side};
        if (L.tail != NIL) pool[L.tail].next = oi; else L.head = oi;
        L.tail = oi; L.qty += qty; L.count++;
        if (best[side] == NIL || (side == 0 ? li > best[0] : li < best[1])) best[side] = li;
        map.put(id, oi);
        return 0;
    }
    void unlink(int32_t oi) {
        Order &o = pool[oi]; Level &L = lv[o.side][o.level];
        if (o.prev != NIL) pool[o.prev].next = o.next; else L.head = o.next;
        if (o.next != NIL) pool[o.next].prev = o.prev; else L.tail = o.prev;
        L.count--; map.del(o.id); freelist.push_back(oi);
        if (L.count == 0 && best[o.side] == o.level) rescan(o.side);
    }
    int64_t reduce(int64_t id, int64_t q) {       // execute or partial cancel
        int32_t oi = map.get(id); if (oi == NIL) return -1;
        Order &o = pool[oi]; int64_t t = q < o.qty ? q : o.qty;
        o.qty -= t; lv[o.side][o.level].qty -= t;
        if (o.qty == 0) unlink(oi);
        return t;
    }
    int64_t cancel(int64_t id) {
        int32_t oi = map.get(id); if (oi == NIL) return -1;
        int64_t q = pool[oi].qty; lv[pool[oi].side][pool[oi].level].qty -= q; unlink(oi); return q;
    }
    int64_t market(int side, int64_t qty) {       // aggressor side; sweeps the opposite book
        int s = side == 0 ? 1 : 0; int64_t done = 0;
        while (qty > 0 && best[s] != NIL) {
            Level &L = lv[s][best[s]];
            int32_t oi = L.head; int64_t t = qty < pool[oi].qty ? qty : pool[oi].qty;
            pool[oi].qty -= t; L.qty -= t; qty -= t; done += t;
            if (pool[oi].qty == 0) unlink(oi);
        }
        return done;
    }
};

}  // namespace

extern "C" {
void *pb_new(int64_t base_px, int32_t n_levels, int64_t capacity) { return new Book(base_px, n_levels, (size_t)capacity); }
void pb_free(void *b) { delete (Book *)b; }
int pb_add(void *b, int64_t id, int side, int64_t px, int64_t qty) { return ((Book *)b)->add(id, side, px, qty); }
int64_t pb_cancel(void *b, int64_t id) { return ((Book *)b)->cancel(id); }
int64_t pb_execute(void *b, int64_t id, int64_t q) { return ((Book *)b)->reduce(id, q); }
int64_t pb_market(void *b, int side, int64_t q) { return ((Book *)b)->market(side, q); }
int64_t pb_best(void *b, int side) { Book *k = (Book *)b; return k->best[side] == NIL ? -1 : k->base + k->best[side]; }
int64_t pb_level_qty(void *b, int side, int64_t px) { Book *k = (Book *)b; int64_t i = px - k->base; return (i < 0 || i >= k->nlev) ? 0 : k->lv[side][i].qty; }

// ops: n × 5 int64 [kind(0 add,1 cancel,2 execute,3 market), id, side, px, qty]; out_ns: n per-op latencies
int64_t pb_replay(void *b, const int64_t *ops, int64_t n, int64_t *out_ns, int64_t *checksum) {
    Book *k = (Book *)b; int64_t cs = 0;
    using clk = std::chrono::steady_clock;
    for (int64_t i = 0; i < n; ++i) {
        const int64_t *o = ops + 5 * i;
        auto t0 = clk::now();
        switch (o[0]) {
            case 0: cs += k->add(o[1], (int)o[2], o[3], o[4]); break;
            case 1: cs += k->cancel(o[1]); break;
            case 2: cs += k->reduce(o[1], o[4]); break;
            default: cs += k->market((int)o[2], o[4]); break;
        }
        auto t1 = clk::now();
        if (out_ns) out_ns[i] = std::chrono::duration_cast<std::chrono::nanoseconds>(t1 - t0).count();
    }
    if (checksum) *checksum = cs;
    return n;
}
}
