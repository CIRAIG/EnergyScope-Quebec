# Writes the reference value of every cost / limit parameter AS THE PATHWAY MODEL LOADS THEM (all years at once, with the pathway data files that
# override some of them: hurdle rate, discount rate, some capacity limits...). Same line format as dump_refvalues.jl.
# usage: julia --project=<EnergyScopeQC> dump_refvalues_pathway.jl <file list> <output tsv> <parameters> <monthly parameters> <system parameters>
using EnergyScopeQC.AmplDat, EnergyScopeQC.QCFiles
list, out = ARGS[1], ARGS[2]
plain, monthly, system = [split(ARGS[i], ","; keepempty=false) for i in 3:5]
db = load_pathway_base(read_file_list(list))
year(s) = startswith(string(s), "YEAR_") ? string(s) : "all"
open(out, "w") do io
    for name in plain, (k, v) in get(db.params, name, Dict())
        k isa Tuple && length(k) == 2 && v isa Number && println(io, name, "\t", k[1], "\t", k[2], "\t", repr(Float64(v)))
    end
    for name in system, (k, v) in get(db.params, name, Dict())
        k isa Tuple && length(k) == 1 && v isa Number && println(io, name, "\t", year(k[1]), "\t", string(k[1]), "\t", repr(Float64(v)))
    end
    for name in monthly                                                 # one value per month: the average is shown
        s = Dict{Tuple{String,String},Dict{Int,Float64}}()
        for (k, v) in get(db.params, name, Dict())
            k isa Tuple && length(k) == 3 && v isa Number && (get!(s, (string(k[1]), string(k[2])), Dict{Int,Float64}())[Int(k[3])] = Float64(v))
        end
        for ((y, r), ms) in s
            println(io, name, "\t", y, "\t", r, "\t", repr(sum(values(ms)) / length(ms)))
            for (m, v) in ms                                            # and each month, as  name#month
                println(io, name, "#", m, "\t", y, "\t", r, "\t", repr(v))
            end
        end
    end
end
