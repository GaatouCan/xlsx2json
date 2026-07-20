# Config Table Spec (xlsx → json → C++ LogicConfig)

This document defines all conventions of the project's config toolchain. It is the
authoritative spec for the two scripts `xlsx2json.py` and `cpp_generator.py`. When
modifying the scripts or adding new config tables, follow this document.

---

## 1. Toolchain Overview

```
config/xlsx/<table>.xlsx ──xlsx2json.py──▶ config/json/<directory>.json
                         └cpp_generator.py─▶ LogicConfig_<Class>.h / .cpp
```

- **xlsx2json.py**: merges all data worksheets of one xlsx into a **single** json file.
- **cpp_generator.py**: reads the same xlsx metadata and generates the `LogicConfig_<Class>`
  subclass header and source files.
- Both scripts share the parsing logic in `core.py` (`read_xlsx_metadata` / `parse_xlsx_metadata`).

### Command line

```bash
# Generate json (input may be a single file or a directory)
py -3 src/xlsx2json.py --input config/xlsx --output config/json

# Generate cpp
py -3 src/cpp_generator.py --input config/xlsx --output config/cpp
```

> Environment note: on Windows `python` is a broken Store stub; you must use `py -3`
> (Python 3.14). When walking a directory, files starting with `~` / `~$` (Excel temp
> lock files) are skipped.

---

## 2. XLSX Format Spec

One xlsx file = one "config table", containing **1 manifest worksheet + N data worksheets**.

### 2.1 First worksheet: manifest

Only the first two rows are read, as vertical key/value pairs:

| Row | Meaning | Example |
|-----|---------|---------|
| row0 | Keys | `Directory` `Desc` `Class` `avatar` `avatar_frame` `background` |
| row1 | Values | `appear` `Appearance config` `Appearance` `avatar` `avatar_frame` `background` |

Fixed keys:

| Key | Meaning | Usage |
|-----|---------|-------|
| `Directory` | output directory / json file name | generates `<Directory>.json` (e.g. `appear.json`). **Required**, error if missing. |
| `Class` | C++ class name | generates `LogicConfig_<Class>` (e.g. `LogicConfig_Appearance`). |
| `Desc` | table description | metadata only, not emitted into outputs. |

All other keys = **each data worksheet name → that sheet's json_name** (the key used in
json, and the naming base for the C++ struct / member / interfaces).

### 2.2 Data worksheets

The first 4 rows are headers; data starts at row 5 (index 4):

| Row (0-based) | Meaning |
|---------------|---------|
| row0 | field description (desc, comment only) |
| row1 | **field name** (name; columns with empty name are ignored) |
| row2 | **type** (type, see 2.3) |
| row3 | **target** (delivery target, see 2.5) |
| row4+ | data rows |

**Data read termination**: starting from row4, read rows sequentially and **stop the current
worksheet as soon as a row whose first column is empty (NaN) is reached**.

### 2.3 Field type (type)

Format is `base_type` or `base_type;modifier`.

Valid base types (`VALID_TYPES`):

| type | json output | C++ type |
|------|-------------|----------|
| `int` | number | `int` (default `= 0`) |
| `float` | number | `float` (default `= 0`) |
| `string` | string | `std::string` |
| `object` | raw JSON (object or array) | `nlohmann::json` |
| `item` | `{"item_id":int,"num":int}` | `ItemConfigData` |
| `itemlist` | array of items | `ItemConfigList` |

- `object`: the cell content must be valid JSON and parse to an object or array, otherwise error.
- `item`: cell format `item_id:num` (e.g. `20001:1`).
- `itemlist`: multiple items separated by `|` (e.g. `10011:2|10012:3`).
- `string` / `item` / `itemlist`: an empty cell ⇒ **the field is skipped** (key omitted in json).

### 2.4 Modifier — index / key

Optional modifiers (`VALID_MODIFIERS`): `index` or `key`.

| Modifier | Semantics | C++ container | Constraint |
|----------|-----------|---------------|------------|
| `index` | contiguous subscript | `vector<...>` | data must be read in contiguous order 0,1,2… |
| `key`   | unique but non-contiguous | `flat_hash_map<int, ...>` | any int key |

Rules:

- `index` / `key` **can only modify `int`**, otherwise error.
- A worksheet's index depth = number of fields carrying index/key, **max 3 levels** (`_MAX_INDEX_DEPTH`).
- Containers nest by **field declaration order, left-to-right = outer-to-inner**.
- A worksheet with no index/key field = **single-row config** (only the first data row is read).

### 2.5 Delivery target (target)

Whether a field is delivered to the server: the `target` string **contains `s`** ⇒ `is_server == True`.

- Only `is_server` fields are written into json and emitted into the C++ struct.
- Client-only fields (e.g. target=`c`) are filtered out and do not appear in outputs.

---

## 3. Generated JSON Format

One xlsx → one `<Directory>.json`. The top-level object's keys are each worksheet's
`json_name`, and the values are that sheet's **data array** (even a single-row config is an array).

```jsonc
// appear.json (Directory=appear, three worksheets)
{
    "avatar":       [ { "id": 1, "rare": 2, "consume": [ {"item_id":100,"num":5} ] }, ... ],
    "avatar_frame": [ ... ],
    "background":   [ ... ]
}
```

- Each element = one data row, keyed by field name, containing only `is_server` fields.
- Empty string/item/itemlist fields are omitted.
- `item` → `{"item_id":..,"num":..}`; `itemlist` → array; `object` → raw.

---

## 4. Generated C++ Interface (LogicConfig_\<Class\>)

Each worksheet generates a struct `\<Pascal(json_name)\>Data` and a set of interfaces.
**Naming convention: data types use the `Data` suffix; public interfaces uniformly use the `Config` suffix.**

### 4.1 Struct

```cpp
struct AvatarData {
    int id = 0;
    int rare = 0;
    ItemConfigList consume;
};
```

Field order matches the xlsx; `int`/`float` default to `= 0`.

### 4.2 Private members (containers)

Nested containers are generated by index depth, with a `// index: a(index) -> b(key) -> ...`
comment (single-level members carry it too):

| Index combination | Member container type |
|-------------------|----------------------|
| single-row config (no index/key) | `AvatarData base_;` |
| `index` | `vector<T>` |
| `key` | `flat_hash_map<int, T>` |
| `index,index` | `vector<vector<T>>` |
| `key,key` | `flat_hash_map<int, flat_hash_map<int, T>>` |
| `index,key` | `vector<flat_hash_map<int, T>>` |
| `key,index` | `flat_hash_map<int, vector<T>>` |
| `index,key,index` | `vector<flat_hash_map<int, vector<T>>>` |

Member naming: multi-row = `\<json_name\>s_`, single-row = `\<json_name\>_`.

### 4.3 Public interfaces (by worksheet type)

**Single-row config** (no index/key):

```cpp
[[nodiscard]] const AvatarData &getAvatarConfig() const;   // returns the unique config
```

**Multi-row config — generic lookup** (drills down level by level over all keys; returns nullptr if any level is missing):

```cpp
[[nodiscard]] const AvatarData *findAvatarConfig(int id) const;                    // single level
[[nodiscard]] const IdxKeyIdxData *findIdxKeyIdxConfig(int a, int b, int c) const; // multi level
```

**Multi-row config — traversal**:

- **Single-level container**: only one traversal interface. If the leaf is `index` (vector),
  it gets an extra `bool reverse = false` parameter for reverse iteration; `key` (map)
  iterates over values, with no reverse.

  ```cpp
  void foreachAvatarConfig(const std::function<bool(const AvatarData &)> &func,
                           bool reverse = false) const;
  ```

- **Multi-level container**: two interfaces.
  - `foreachAll\<X\>Config(func)`: deep-traverses all nested elements.
  - `foreach\<X\>Config(first n-1 keys..., func[, reverse])`: locates the innermost container
    by the first n-1 keys, then traverses only that container; carries `reverse` when the leaf
    is a vector.

  ```cpp
  void foreachAllIdxKeyConfig(const std::function<bool(const IdxKeyData &)> &func) const;
  void foreachIdxKeyConfig(int grp,
                           const std::function<bool(const IdxKeyData &)> &func) const;
  ```

> Every traversal callback `func` **stops early** when it returns `false`.
> The `reverse` parameter **exists only when the innermost container is a vector (index)**.

### 4.4 Loading logic (private)

- `int load() override`: after `INIT_LOGIC_CONFIG("config/json/\<directory\>.json")`, it
  dispatches each worksheet via `LOAD_LOGIC_CONFIG("\<json_name\>", load\<X\>Config)`.
- `load\<X\>Config(const nlohmann::json &data)`:
  - single-row config: takes `data.at(0)` to read the first entry.
  - multi-row config: iterates the array, builds `cfg` per row, then writes into the container:
    - `index` intermediate level: `resize` to grow, `assert` that the subscript is contiguous
      (no skipping); innermost level `push_back` with `assert(cfg.x == size())`.
    - `key`: directly `map[cfg.x] = cfg` / `map[cfg.x]` to fetch the sub-container.
  - tables containing `index` will `#include <cassert>`.
- Field reads: scalars via `node.at("f").get<T>()`; `item`/`itemlist` guarded by
  `node.contains("f")` then `read` / `ItemConfigData::readFromConfig`.

---

## 5. Constraint Quick Reference

1. Manifest `Directory` is required, otherwise error.
2. `index`/`key` only on `int`; max 3 index levels per table.
3. Container nesting order = field declaration order (left→outer, right→inner).
4. `index` data must be contiguous by subscript (runtime assert).
5. Only fields whose `target` contains `s` enter json / C++.
6. Reading stops at the first row whose first column is empty.
7. Naming: types `*Data`, public APIs `*Config`.
8. `reverse` is provided only when the innermost container is a vector.
