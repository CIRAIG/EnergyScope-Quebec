"""
Data files of ES-QC and the sets computed by the `.mod`.

The list of files is not declared here: it comes from Python (`shared.utils.pathway_julia_files` and
`snapshot_julia_files`, the same lists as the AMPL run) and is passed to the functions below. It holds `.mod` files
(no data: only their `param` declarations and `default` clauses are read) and `.dat` files (the data, loaded in order).
"""
module QCFiles

using ..AmplDat

export repo_root, read_file_list, new_store, window_sets_text, load_pathway, load_pathway_base, snapshot_sets_text, load_snapshot, derived_sets

"Paths listed one per line in a text file (the way the scripts and tests receive a list of files)."
read_file_list(path) = filter(!isempty, String.(strip.(readlines(path))))

"""
    new_store(files; derived) -> (DataStore, dat files)

Splits `files` into `.mod` (their declarations and `default` clauses go into the store) and `.dat` (returned, to be loaded).
"""
function new_store(files; derived=derived_sets())
    mods = filter(f -> endswith(f, ".mod"), files)
    DataStore(; defaults=read_param_defaults(mods), decls=read_param_decls(mods), derived), filter(f -> !endswith(f, ".mod"), files)
end

"Repository root of ES-QC (this package is in projects/opensource/EnergyScopeQC)."
repo_root() = normpath(joinpath(@__DIR__, "..", "..", "..", ".."))

"""
Sets of the single window (equivalent of `AmplPreProcessor.write_seq_opti(0)` with `N_year_opti=30`, no overlap):
all years but `YEAR_2015`, all phases but `2015_2020`, `YEAR_ONE` and `YEAR_ONE_NEXT` empty.
"""
function window_sets_text(db::DataStore)
    years = [string(y) for y in db.sets["YEARS"] if string(y) != "YEAR_2015"]
    phases = [string(p) for p in db.sets["PHASE"] if string(p) != "2015_2020"]
    "set YEARS_WND := $(join(years, ' ')); set PHASE_WND := $(join(phases, ' ')); " *
    "set YEARS_UP_TO := $(join(years, ' ')); set PHASE_UP_TO := $(join(phases, ' ')); " *
    "set YEAR_ONE; set YEAR_ONE_NEXT;"
end

"""
    load_pathway(files; root, derived) -> DataStore

Pathway data for perfect foresight: the `files` (`shared.utils.pathway_julia_files`), then the window sets.
"""
function load_pathway(files; root=repo_root(), derived=derived_sets())
    db = load_pathway_base(files; root, derived)
    load_dat_string!(db, window_sets_text(db); name="<single window>")
    db
end

"""
    load_pathway_base(files; root, derived) -> DataStore

Pathway data **without the window sets** (`YEARS_WND`, `PHASE_UP_TO`, `YEAR_ONE`...). Read once, then
copied (`deepcopy`) for each window of the myopic mode, which loads its own sets file (`PES_seq_opti.dat`).
`remaining_years` contains all phases: AMPL only keeps those of the window, but the values are the same.
"""
function load_pathway_base(files; root=repo_root(), derived=derived_sets())
    db, dats = new_store(files; derived)
    load_dat_files!(db, dats)
    db
end

"""
`QC_set_snapshot.dat` is rewritten by `load_snapshot` at every call; the same content is generated here in memory
(without touching the file) and loaded before the others.
"""
snapshot_sets_text(year) =
    "set YEARS := YEAR_$year; set YEAR_ONE := ; set YEARS_WND := YEAR_$year; set YEARS_UP_TO := YEAR_$year;"

"""
    load_snapshot(year, files; root) -> DataStore

Data of a snapshot run: year sets reduced to `year`, then the `files` of the year (`shared.utils.snapshot_julia_files`).
"""
function load_snapshot(year, files; root=repo_root(), derived=derived_sets())
    db, dats = new_store(files; derived)
    load_dat_string!(db, snapshot_sets_text(year); name="<snapshot sets $year>")
    load_dat_files!(db, dats)
end

# QC_es_main.mod:52 and :70
ccus(db) = unique!(vcat(getset(db, "TECHNOLOGIES_OF_CC"), getset(db, "TECHNOLOGIES_OF_CCS"), getset(db, "TECHNOLOGIES_OF_CCU")))
function technologies(db)
    s = db.sets
    end_uses_types = unique!(Any[x for c in s["END_USES_CATEGORIES"] for x in db.isets["END_USES_TYPES_OF_CATEGORY"][(c,)]])
    from_types = Any[j for i in end_uses_types for j in db.isets["TECHNOLOGIES_OF_END_USES_TYPE"][(i,)]]
    unique!(vcat(from_types, s["STORAGE_TECH"], s["INFRASTRUCTURE"], getset(db, "TECHNOLOGIES_OF_CCUS"),
                 s["TECHNOLOGIES_OF_IND"], s["TECHNOLOGIES_OF_PRIVATEMOB_ALL_DISTANCES"],
                 s["TECHNOLOGIES_OF_PUBLICMOB_ALL_DISTANCES"], s["TECHNOLOGIES_OF_FREIGHTMOB_ALL_DISTANCES"]))
end
derived_sets() = Dict{String,Function}("TECHNOLOGIES" => technologies, "TECHNOLOGIES_OF_CCUS" => ccus)

end
