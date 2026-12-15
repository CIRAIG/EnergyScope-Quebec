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
    end
end
open(out, "w") do io
    for name in plain
        for (k, v) in get(db.params, name, Dict())
            k isa Tuple && length(k) == 2 && v isa Number && println(io, name, "\t", k[1], "\t", k[2], "\t", repr(Float64(v)))
        end
    end
    for name in monthly                                                 # one value per month: the average is shown
        s = Dict{Tuple{String,String},Vector{Float64}}()
        for (k, v) in get(db.params, name, Dict())
            k isa Tuple && length(k) == 3 && v isa Number && push!(get!(s, (string(k[1]), string(k[2])), Float64[]), Float64(v))
        end
        for ((y, r), vs) in s
            println(io, name, "	", y, "	", r, "	", repr(sum(vs) / length(vs)))
        end
    end
end
