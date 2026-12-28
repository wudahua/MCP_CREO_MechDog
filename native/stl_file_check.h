// BUG-130: SDK-independent ASCII STL acceptance.
//
// The old export path trusted the Triangulation API's nested pointers and
// wrote whatever it found. This header validates the exported file itself:
// syntax, finite coordinates, facet budget and byte budget. It never loads the
// whole file, never calls Toolkit and never connects to Creo.
#pragma once

#include <array>
#include <cmath>
#include <cstdint>
#include <cstdlib>
#include <filesystem>
#include <fstream>
#include <limits>
#include <optional>
#include <sstream>
#include <stdexcept>
#include <string>
#include <unordered_map>
#include <vector>

// Volumes here use the coordinates written to the STL (model units).
struct StlVolumeCheck {
    double kernel;
    double tolerance;

    bool accepts(double mesh) const {
        return std::isfinite(kernel) && kernel > 0 && std::isfinite(mesh) && mesh > 0 &&
               std::abs(mesh - kernel) <= tolerance * kernel;
    }
};

struct StlOutputLimits {
    std::uint64_t max_facets = 2000000;
    std::uint64_t max_bytes = 512ull * 1024 * 1024;
    std::optional<StlVolumeCheck> volume_check;
};

struct StlFileStats {
    double signed_volume = 0;
    std::uint64_t facet_count = 0;
    std::uint64_t bytes = 0;
    std::array<double, 3> min = {std::numeric_limits<double>::infinity(),
                                 std::numeric_limits<double>::infinity(),
                                 std::numeric_limits<double>::infinity()};
    std::array<double, 3> max = {-std::numeric_limits<double>::infinity(),
                                 -std::numeric_limits<double>::infinity(),
                                 -std::numeric_limits<double>::infinity()};
    // Lightweight welded topology audit (computed when facet_count <= 250000).
    bool topology_checked = false;
    std::uint64_t vertex_count = 0;
    std::uint64_t edge_count = 0;
    std::uint64_t open_boundary_edges = 0;
    std::uint64_t non_manifold_edges = 0;
    std::int64_t euler_number = 0;
    bool is_watertight = false;
};

class StlFileError : public std::runtime_error {
  public:
    enum class Reason {
        open_failed,
        empty,
        too_many_bytes,
        too_many_facets,
        truncated,
        malformed,
        non_finite,
    };
    StlFileError(Reason reason, const std::string &message)
        : std::runtime_error(message), reason(reason) {
    }
    Reason reason;
};

namespace stl_file_check_detail {

inline std::vector<std::string> tokens(const std::string &line) {
    std::istringstream stream(line);
    std::vector<std::string> result;
    std::string token;
    while (stream >> token)
        result.push_back(token);
    return result;
}

inline std::string lowered(std::string value) {
    for (char &c : value)
        if (c >= 'A' && c <= 'Z')
            c = static_cast<char>(c - 'A' + 'a');
    return value;
}

inline double coordinate(const std::string &token, std::uint64_t line_number) {
    const char *begin = token.c_str();
    char *end = nullptr;
    const double value = std::strtod(begin, &end);
    if (end == begin || *end != '\0' || !std::isfinite(value))
        throw StlFileError(StlFileError::Reason::non_finite,
                           "non-finite vertex coordinate at line " + std::to_string(line_number) +
                               ": " + token);
    return value;
}

inline void observe_bounds(StlFileStats &stats, const double vertex[3]) {
    for (int axis = 0; axis < 3; ++axis) {
        if (vertex[axis] < stats.min[axis])
            stats.min[axis] = vertex[axis];
        if (vertex[axis] > stats.max[axis])
            stats.max[axis] = vertex[axis];
    }
}

struct TopoVertexKey {
    std::int64_t x = 0, y = 0, z = 0;
    bool operator==(const TopoVertexKey &other) const {
        return x == other.x && y == other.y && z == other.z;
    }
};

struct TopoVertexKeyHash {
    std::size_t operator()(const TopoVertexKey &k) const {
        std::size_t h = static_cast<std::size_t>(k.x) * 73856093u;
        h ^= static_cast<std::size_t>(k.y) * 19349663u;
        h ^= static_cast<std::size_t>(k.z) * 83492791u;
        return h;
    }
};

inline std::uint64_t topo_edge_key(std::uint32_t a, std::uint32_t b) {
    const std::uint64_t lo = static_cast<std::uint64_t>(a < b ? a : b);
    const std::uint64_t hi = static_cast<std::uint64_t>(a < b ? b : a);
    return (lo << 32) | hi;
}

} // namespace stl_file_check_detail

// Streams a complete ASCII STL and reports facet count, bytes and bounds.
// Every malformed/truncated/non-finite/over-budget file throws StlFileError
// with a distinct reason; a syntactically valid but facet-less file is
// rejected as empty instead of being reported as a successful export.
inline StlFileStats validate_ascii_stl(const std::filesystem::path &file,
                                       const StlOutputLimits &limits = {}) {
    using namespace stl_file_check_detail;
    std::error_code size_error;
    std::uintmax_t size = std::filesystem::file_size(file, size_error);
    if (size_error)
        throw StlFileError(StlFileError::Reason::open_failed,
                           "cannot read STL file size: " + size_error.message());
    if (size == 0)
        throw StlFileError(StlFileError::Reason::empty, "STL file is empty");
    if (size > limits.max_bytes)
        throw StlFileError(StlFileError::Reason::too_many_bytes,
                           "STL file exceeds the byte budget: " + std::to_string(size));

    std::ifstream input(file, std::ios::binary);
    if (!input)
        throw StlFileError(StlFileError::Reason::open_failed, "cannot open STL file");

    enum class Phase {
        Header,
        Facet,
        OuterLoop,
        Vertex,
        EndLoop,
        EndFacet,
        Done
    };
    Phase phase = Phase::Header;
    int vertices = 0;
    double origin[3] = {}, triangle[3][3] = {};
    double compensation = 0;
    std::uint64_t line_number = 0;
    StlFileStats stats;
    stats.bytes = static_cast<std::uint64_t>(size);
    constexpr std::uint64_t kMaxTopoFacets = 250000;
    constexpr double kTopoWeldTol = 1.0e-6;
    bool track_topo = true;
    std::unordered_map<TopoVertexKey, std::uint32_t, TopoVertexKeyHash> topo_verts;
    std::unordered_map<std::uint64_t, std::uint32_t> topo_edges;
    std::uint32_t tri_ids[3] = {0, 0, 0};

    std::string line;
    while (std::getline(input, line)) {
        ++line_number;
        const std::vector<std::string> parts = tokens(line);
        if (parts.empty())
            continue;
        const std::string keyword = lowered(parts[0]);
        switch (phase) {
        case Phase::Header:
            if (keyword != "solid")
                throw StlFileError(StlFileError::Reason::malformed,
                                   "STL does not start with solid at line " +
                                       std::to_string(line_number));
            phase = Phase::Facet;
            break;
        case Phase::Facet:
            if (keyword == "endsolid") {
                phase = Phase::Done;
                break;
            }
            if (keyword != "facet")
                throw StlFileError(StlFileError::Reason::malformed,
                                   "expected facet at line " + std::to_string(line_number));
            phase = Phase::OuterLoop;
            break;
        case Phase::OuterLoop:
            if (parts.size() < 2 || keyword != "outer" || lowered(parts[1]) != "loop")
                throw StlFileError(StlFileError::Reason::malformed,
                                   "expected outer loop at line " + std::to_string(line_number));
            vertices = 0;
            phase = Phase::Vertex;
            break;
        case Phase::Vertex:
            if (keyword != "vertex" || parts.size() < 4)
                throw StlFileError(StlFileError::Reason::truncated,
                                   "facet has fewer than three vertices before line " +
                                       std::to_string(line_number));
            {
                double vertex[3];
                for (int axis = 0; axis < 3; ++axis)
                    vertex[axis] = coordinate(parts[axis + 1], line_number);
                observe_bounds(stats, vertex);
                if (track_topo) {
                    const TopoVertexKey vk{
                        static_cast<std::int64_t>(std::llround(vertex[0] / kTopoWeldTol)),
                        static_cast<std::int64_t>(std::llround(vertex[1] / kTopoWeldTol)),
                        static_cast<std::int64_t>(std::llround(vertex[2] / kTopoWeldTol))};
                    auto it = topo_verts.find(vk);
                    if (it == topo_verts.end()) {
                        const std::uint32_t id = static_cast<std::uint32_t>(topo_verts.size());
                        topo_verts.emplace(vk, id);
                        tri_ids[vertices] = id;
                    } else {
                        tri_ids[vertices] = it->second;
                    }
                }
                // Translate around a mesh vertex to avoid cancellation far from the origin.
                for (int axis = 0; axis < 3; ++axis) {
                    if (!stats.facet_count && !vertices)
                        origin[axis] = vertex[axis];
                    triangle[vertices][axis] = vertex[axis] - origin[axis];
                }
                if (vertices == 2) {
                    if (track_topo) {
                        ++topo_edges[topo_edge_key(tri_ids[0], tri_ids[1])];
                        ++topo_edges[topo_edge_key(tri_ids[1], tri_ids[2])];
                        ++topo_edges[topo_edge_key(tri_ids[2], tri_ids[0])];
                    }
                    const auto &[a, b, c] = triangle;
                    const double term =
                        (a[0] * (b[1] * c[2] - b[2] * c[1]) + a[1] * (b[2] * c[0] - b[0] * c[2]) +
                         a[2] * (b[0] * c[1] - b[1] * c[0])) /
                        6.0;
                    const double delta = term - compensation;
                    const double next = stats.signed_volume + delta;
                    compensation = (next - stats.signed_volume) - delta;
                    stats.signed_volume = next;
                }
            }
            if (++vertices == 3)
                phase = Phase::EndLoop;
            break;
        case Phase::EndLoop:
            if (keyword != "endloop")
                throw StlFileError(StlFileError::Reason::truncated,
                                   "missing endloop at line " + std::to_string(line_number));
            phase = Phase::EndFacet;
            break;
        case Phase::EndFacet:
            if (keyword != "endfacet")
                throw StlFileError(StlFileError::Reason::truncated,
                                   "missing endfacet at line " + std::to_string(line_number));
            if (++stats.facet_count > limits.max_facets)
                throw StlFileError(StlFileError::Reason::too_many_facets,
                                   "STL exceeds the facet budget: " +
                                       std::to_string(stats.facet_count));
            if (track_topo && stats.facet_count > kMaxTopoFacets) {
                track_topo = false;
                topo_verts.clear();
                topo_edges.clear();
            }
            phase = Phase::Facet;
            break;
        case Phase::Done:
            throw StlFileError(StlFileError::Reason::malformed,
                               "content after endsolid at line " + std::to_string(line_number));
        }
    }
    if (input.bad())
        throw StlFileError(StlFileError::Reason::open_failed, "error while reading STL file");
    if (phase != Phase::Done)
        throw StlFileError(StlFileError::Reason::truncated,
                           "STL ended before endsolid at line " + std::to_string(line_number));
    if (stats.facet_count == 0)
        throw StlFileError(StlFileError::Reason::empty, "STL contains no facets");
    if (track_topo) {
        stats.topology_checked = true;
        stats.vertex_count = static_cast<std::uint64_t>(topo_verts.size());
        stats.edge_count = static_cast<std::uint64_t>(topo_edges.size());
        for (const auto &entry : topo_edges) {
            if (entry.second == 1)
                ++stats.open_boundary_edges;
            else if (entry.second > 2)
                ++stats.non_manifold_edges;
        }
        stats.euler_number = static_cast<std::int64_t>(stats.vertex_count) -
                             static_cast<std::int64_t>(stats.edge_count) +
                             static_cast<std::int64_t>(stats.facet_count);
        stats.is_watertight = (stats.open_boundary_edges == 0 && stats.non_manifold_edges == 0);
    }
    return stats;
}
