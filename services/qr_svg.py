"""Pure-Python ISO/IEC 18004 QR Code (Byte mode, ECC Level M) SVG generator."""

from __future__ import annotations

from xml.sax.saxutils import escape

# GF(256) tables with primitive polynomial 0x11d (x^8 + x^4 + x^3 + x^2 + 1)
_EXP = [0] * 512
_LOG = [0] * 256
_x = 1
for _i in range(255):
    _EXP[_i] = _x
    _LOG[_x] = _i
    _x <<= 1
    if _x & 0x100:
        _x ^= 0x11D
for _i in range(255, 512):
    _EXP[_i] = _EXP[_i - 255]


def _gf_mul(a: int, b: int) -> int:
    if a == 0 or b == 0:
        return 0
    return _EXP[_LOG[a] + _LOG[b]]


def _rs_generator_poly(deg: int) -> list[int]:
    poly = [1]
    for i in range(deg):
        nxt = [0] * (len(poly) + 1)
        root = _EXP[i]
        for j, coeff in enumerate(poly):
            nxt[j] ^= coeff
            nxt[j + 1] ^= _gf_mul(coeff, root)
        poly = nxt
    return poly


def _rs_encode(data: list[int], ec_count: int) -> list[int]:
    gen = _rs_generator_poly(ec_count)
    res = data + [0] * ec_count
    for i in range(len(data)):
        coef = res[i]
        if coef != 0:
            for j in range(1, len(gen)):
                res[i + j] ^= _gf_mul(gen[j], coef)
    return res[len(data):]


# Version specs for ECC Level M: (version, total_codewords, groups_of_(blocks, data_cw, ec_cw), alignment_centers)
_VERSION_SPECS_M: list[tuple[int, int, list[tuple[int, int, int]], list[int]]] = [
    (1, 26, [(1, 16, 10)], []),
    (2, 44, [(1, 28, 16)], [6, 18]),
    (3, 70, [(1, 44, 26)], [6, 22]),
    (4, 100, [(2, 32, 18)], [6, 26]),
    (5, 134, [(2, 43, 24)], [6, 30]),
    (6, 172, [(4, 27, 16)], [6, 34]),
    (7, 196, [(4, 31, 18)], [6, 22, 38]),
    (8, 242, [(2, 38, 22), (2, 39, 22)], [6, 24, 42]),
    (9, 292, [(3, 36, 22), (2, 37, 22)], [6, 26, 46]),
    (10, 346, [(4, 43, 26), (1, 44, 26)], [6, 28, 50]),
]

_REMAINDER_BITS = {1: 0, 2: 7, 3: 7, 4: 7, 5: 7, 6: 7, 7: 0, 8: 0, 9: 0, 10: 0}


def _select_version(byte_len: int) -> tuple[int, int, list[tuple[int, int, int]], list[int]]:
    for ver, total_cw, groups, align in _VERSION_SPECS_M:
        total_data_cw = sum(cnt * dcw for cnt, dcw, _ in groups)
        cc_bits = 8 if ver <= 9 else 16
        avail_bits = total_data_cw * 8 - (4 + cc_bits)
        if byte_len * 8 <= avail_bits:
            return ver, total_cw, groups, align
    raise ValueError("URL demasiado larga para QR Code (máx. ~213 bytes en Nivel M).")


def _encode_data_codewords(payload: bytes, ver: int, total_data_cw: int) -> list[int]:
    bits: list[int] = []

    def push_bits(val: int, width: int) -> None:
        for shift in range(width - 1, -1, -1):
            bits.append((val >> shift) & 1)

    # Byte mode = 0100
    push_bits(0b0100, 4)
    cc_bits = 8 if ver <= 9 else 16
    push_bits(len(payload), cc_bits)
    for b in payload:
        push_bits(b, 8)

    max_bits = total_data_cw * 8
    term_len = min(4, max_bits - len(bits))
    bits.extend([0] * term_len)
    while len(bits) % 8 != 0:
        bits.append(0)

    codewords: list[int] = []
    for i in range(0, len(bits), 8):
        val = 0
        for j in range(8):
            val = (val << 1) | bits[i + j]
        codewords.append(val)

    pad_bytes = (0xEC, 0x11)
    pad_idx = 0
    while len(codewords) < total_data_cw:
        codewords.append(pad_bytes[pad_idx % 2])
        pad_idx += 1
    return codewords


def _interleave_blocks(data_cw: list[int], groups: list[tuple[int, int, int]]) -> list[int]:
    data_blocks: list[list[int]] = []
    ec_blocks: list[list[int]] = []
    offset = 0
    for count, dcw, ecw in groups:
        for _ in range(count):
            blk = data_cw[offset:offset + dcw]
            offset += dcw
            data_blocks.append(blk)
            ec_blocks.append(_rs_encode(blk, ecw))

    result: list[int] = []
    max_data = max(len(b) for b in data_blocks)
    for i in range(max_data):
        for b in data_blocks:
            if i < len(b):
                result.append(b[i])
    max_ec = max(len(b) for b in ec_blocks)
    for i in range(max_ec):
        for b in ec_blocks:
            if i < len(b):
                result.append(b[i])
    return result


def _bch_format_bits(ecc_bits: int, mask_id: int) -> int:
    data = (ecc_bits << 3) | mask_id
    d = data << 10
    poly = 0b10100110111
    for i in range(4, -1, -1):
        if d & (1 << (i + 10)):
            d ^= poly << i
    return ((data << 10) | d) ^ 0b101010000010010


def _bch_version_bits(ver: int) -> int:
    d = ver << 12
    poly = 0b1111100100101
    for i in range(5, -1, -1):
        if d & (1 << (i + 12)):
            d ^= poly << i
    return (ver << 12) | d


def _build_base_matrix(ver: int, align_centers: list[int]) -> tuple[list[list[bool]], list[list[bool]]]:
    size = ver * 4 + 17
    modules = [[False] * size for _ in range(size)]
    is_func = [[False] * size for _ in range(size)]

    def set_fn(r: int, c: int, val: bool) -> None:
        modules[r][c] = val
        is_func[r][c] = True

    def place_finder(top: int, left: int) -> None:
        for dr in range(-1, 8):
            for dc in range(-1, 8):
                r, c = top + dr, left + dc
                if 0 <= r < size and 0 <= c < size:
                    in_outer = 0 <= dr <= 6 and 0 <= dc <= 6
                    dark = in_outer and (
                        dr in (0, 6) or dc in (0, 6) or (2 <= dr <= 4 and 2 <= dc <= 4)
                    )
                    set_fn(r, c, dark)

    place_finder(0, 0)
    place_finder(0, size - 7)
    place_finder(size - 7, 0)

    # Alignment patterns
    for r_c in align_centers:
        for c_c in align_centers:
            if is_func[r_c][c_c]:
                continue
            for dr in range(-2, 3):
                for dc in range(-2, 3):
                    dark = max(abs(dr), abs(dc)) != 1
                    set_fn(r_c + dr, c_c + dc, dark)

    # Timing patterns
    for i in range(8, size - 8):
        val = (i % 2 == 0)
        if not is_func[6][i]:
            set_fn(6, i, val)
        if not is_func[i][6]:
            set_fn(i, 6, val)

    # Dark module
    set_fn(size - 8, 8, True)

    # Reserve format info cells
    for i in range(9):
        if not is_func[8][i]:
            is_func[8][i] = True
        if not is_func[i][8]:
            is_func[i][8] = True
    for i in range(size - 8, size):
        is_func[8][i] = True
    for i in range(size - 7, size):
        is_func[i][8] = True

    # Version info for v >= 7
    if ver >= 7:
        vbits = _bch_version_bits(ver)
        for i in range(18):
            bit = bool((vbits >> i) & 1)
            r = i // 3
            c = size - 11 + (i % 3)
            set_fn(r, c, bit)
            set_fn(c, r, bit)

    return modules, is_func


def _place_codewords(
    modules: list[list[bool]],
    is_func: list[list[bool]],
    codewords: list[int],
    remainder_bits: int,
) -> None:
    size = len(modules)
    bit_stream: list[bool] = []
    for cw in codewords:
        for shift in range(7, -1, -1):
            bit_stream.append(bool((cw >> shift) & 1))
    bit_stream.extend([False] * remainder_bits)

    bit_idx = 0
    upward = True
    col = size - 1
    while col > 0:
        if col == 6:
            col -= 1
        row_iter = range(size - 1, -1, -1) if upward else range(size)
        for row in row_iter:
            for dc in (0, -1):
                c = col + dc
                if not is_func[row][c]:
                    modules[row][c] = bit_stream[bit_idx] if bit_idx < len(bit_stream) else False
                    bit_idx += 1
        upward = not upward
        col -= 2


def _mask_cond(mask_id: int, r: int, c: int) -> bool:
    if mask_id == 0:
        return (r + c) % 2 == 0
    if mask_id == 1:
        return r % 2 == 0
    if mask_id == 2:
        return c % 3 == 0
    if mask_id == 3:
        return (r + c) % 3 == 0
    if mask_id == 4:
        return ((r // 2) + (c // 3)) % 2 == 0
    if mask_id == 5:
        return ((r * c) % 2) + ((r * c) % 3) == 0
    if mask_id == 6:
        return (((r * c) % 2) + ((r * c) % 3)) % 2 == 0
    return (((r + c) % 2) + ((r * c) % 3)) % 2 == 0


def _apply_format_bits(modules: list[list[bool]], mask_id: int) -> None:
    size = len(modules)
    # ECC Level M = 00
    fmt = _bch_format_bits(0b00, mask_id)

    # Copy 1 around top-left finder: bit 14 (MSB) at (8, 0) -> bit 0 (LSB) at (0, 8)
    for i in range(6):
        modules[8][i] = bool((fmt >> (14 - i)) & 1)
    modules[8][7] = bool((fmt >> 8) & 1)
    modules[8][8] = bool((fmt >> 7) & 1)
    modules[7][8] = bool((fmt >> 6) & 1)
    for i in range(6):
        modules[5 - i][8] = bool((fmt >> (5 - i)) & 1)

    # Copy 2 around top-right (bits 0..7) and bottom-left (bits 8..14)
    for i in range(8):
        modules[8][size - 1 - i] = bool((fmt >> i) & 1)
    for i in range(8, 15):
        modules[size - 15 + i][8] = bool((fmt >> i) & 1)


def _penalty_score(mat: list[list[bool]]) -> int:
    n = len(mat)
    score = 0

    # Rule 1: 5+ consecutive same-color modules in rows and columns
    for r in range(n):
        run_c = 1
        for c in range(1, n):
            if mat[r][c] == mat[r][c - 1]:
                run_c += 1
            else:
                if run_c >= 5:
                    score += 3 + (run_c - 5)
                run_c = 1
        if run_c >= 5:
            score += 3 + (run_c - 5)

    for c in range(n):
        run_r = 1
        for r in range(1, n):
            if mat[r][c] == mat[r - 1][c]:
                run_r += 1
            else:
                if run_r >= 5:
                    score += 3 + (run_r - 5)
                run_r = 1
        if run_r >= 5:
            score += 3 + (run_r - 5)

    # Rule 2: 2x2 blocks
    for r in range(n - 1):
        for c in range(n - 1):
            v = mat[r][c]
            if v == mat[r][c + 1] == mat[r + 1][c] == mat[r + 1][c + 1]:
                score += 3

    # Rule 3: finder-like 1:1:3:1:1 patterns with 4 light modules
    pat_a = [True, False, True, True, True, False, True, False, False, False, False]
    pat_b = [False, False, False, False, True, False, True, True, True, False, True]
    for r in range(n):
        row = mat[r]
        for c in range(n - 10):
            seg = row[c:c + 11]
            if seg == pat_a or seg == pat_b:
                score += 40
    for c in range(n):
        col = [mat[r][c] for r in range(n)]
        for r in range(n - 10):
            seg = col[r:r + 11]
            if seg == pat_a or seg == pat_b:
                score += 40

    # Rule 4: dark ratio balance
    dark = sum(1 for row in mat for cell in row if cell)
    pct = (dark * 100) / (n * n)
    prev_k = abs(int(pct // 5) * 5 - 50) // 5
    next_k = abs((int(pct // 5) * 5 + 5) - 50) // 5
    score += min(prev_k, next_k) * 10
    return score


def generate_qr_matrix(text: str) -> list[list[bool]]:
    payload = text.encode("utf-8")
    ver, _, groups, align = _select_version(len(payload))
    total_data_cw = sum(cnt * dcw for cnt, dcw, _ in groups)
    data_cw = _encode_data_codewords(payload, ver, total_data_cw)
    final_cw = _interleave_blocks(data_cw, groups)

    modules, is_func = _build_base_matrix(ver, align)
    _place_codewords(modules, is_func, final_cw, _REMAINDER_BITS[ver])

    size = len(modules)
    best_mask = 0
    best_score = 10**9
    best_matrix: list[list[bool]] | None = None

    for mask_id in range(8):
        cand = [row[:] for row in modules]
        for r in range(size):
            for c in range(size):
                if not is_func[r][c] and _mask_cond(mask_id, r, c):
                    cand[r][c] = not cand[r][c]
        _apply_format_bits(cand, mask_id)
        sc = _penalty_score(cand)
        if sc < best_score:
            best_score = sc
            best_mask = mask_id
            best_matrix = cand

    assert best_matrix is not None
    return best_matrix


def generate_qr_svg(
    text: str,
    fg: str = "#FFFFFF",
    bg: str = "transparent",
    size: int = 96,
    quiet: int = 2,
) -> str:
    clean = (text or "").strip()
    if not clean:
        return ""
    matrix = generate_qr_matrix(clean)
    n = len(matrix)
    vb_size = n + 2 * quiet
    rects: list[str] = []
    if bg and bg != "transparent":
        rects.append(f'<rect width="{vb_size}" height="{vb_size}" fill="{escape(bg)}"/>')
    # Combine contiguous horizontal dark modules into single rect elements for crisp compact SVG
    paths: list[str] = []
    for r, row in enumerate(matrix):
        c = 0
        while c < n:
            if row[c]:
                start = c
                while c < n and row[c]:
                    c += 1
                w = c - start
                paths.append(f"M{start + quiet},{r + quiet}h{w}v1h-{w}z")
            else:
                c += 1
    path_d = "".join(paths)
    bg_el = f'<rect width="{vb_size}" height="{vb_size}" fill="{escape(bg)}"/>' if bg and bg != "transparent" else ""
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {vb_size} {vb_size}" '
        f'width="{size}" height="{size}" shape-rendering="crispEdges" role="img" aria-label="QR Code">'
        f'{bg_el}<path d="{path_d}" fill="{escape(fg)}"/></svg>'
    )
