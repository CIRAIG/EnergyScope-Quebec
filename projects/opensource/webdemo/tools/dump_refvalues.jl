# Writes the reference value of every cost / limit parameter of one year, as read from the data files.
# usage: julia --project=<EnergyScopeQC> dump_refvalues.jl <year> <file list> <output tsv> <parameters> <monthly parameters> [<sets output>]
# (the two lists, comma-separated, come from schema.py through build_refvalues.py)
using EnergyScopeQC.AmplDat, EnergyScopeQC.QCFiles
year, list, out = parse(Int, ARGS[1]), ARGS[2], ARGS[3]
plain, monthly = split(ARGS[4], ","; keepempty=false), split(ARGS[5], ","; keepempty=false)
db = load_snapshot(year, read_file_list(list))
if length(ARGS) >= 6                                                    # sets of the model, computed as the model does (TECHNOLOGIES is derived in the .mod)
    open(ARGS[6], "w") do io
        for name in ("TECHNOLOGIES",), x in AmplDat.getset(db, name)
            println(io, name, "	", x)
        end
        best = Dict{String,Tuple{String,Float64}}()                     # main output layer of each technology: the layer with the largest positive coefficient
        for (k, v) in get(db.params, "layers_in_out", Dict())
            k isa Tuple && length(k) == 3 && v isa Number && v > 0 && v > get(best, string(k[2]), ("", 0.0))[2] && (best[string(k[2])] = (string(k[3]), Float64(v)))
        end
        for (t, (l, _)) in best
            println(io, "MAIN_LAYER", "	", t, "|", l)
        end
    end
end
open(out, "w") do io
    for name in plain
        for (k, v) in get(db.params, name, Dict())
            k isa Tuple && length(k) == 2 && v isa Number && println(io, name, "\t", k[1], "\t", k[2], "\t", repr(Float64(v)))
        end
    end
    if length(ARGS) >= 7                                                # parameters of the whole system: indexed by year or by month only
        for name in split(ARGS[7], ","; keepempty=false), (k, v) in get(db.params, name, Dict())
            k isa Tuple && length(k) == 1 && v isa Number && println(io, name, "	", year, "	", string(k[1]), "	", repr(Float64(v)))
        end
    end
    for name in monthly                                                 # one value per month: the average is shown
        s = Dict{Tuple{String,String},Dict{Int,Float64}}()
        for (k, v) in get(db.params, name, Dict())
            k isa Tuple && length(k) == 3 && v isa Number && (get!(s, (string(k[1]), string(k[2])), Dict{Int,Float64}())[Int(k[3])] = Float64(v))
        end
        for ((y, r), ms) in s
            println(io, name, "	", y, "	", r, "	", repr(sum(values(ms)) / length(ms)))
            for (m, v) in ms                                            # and each month, as  name#month
                println(io, name, "#", m, "	", y, "	", r, "	", repr(v))
            end
        end
    end
end
