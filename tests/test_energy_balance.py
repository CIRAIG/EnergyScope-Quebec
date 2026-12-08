import pytest
import pandas as pd
import re
from shared.utils import load_snapshot, run_model

def test_energy_balance():

    imbalanced_technos_dict = {}
    imbalanced_technos_list_all_years = []
    
    for year in [2020, 2025, 2030, 2035, 2040, 2045, 2050]:
        model = load_snapshot(year)
        results = run_model(model)

        layers_in_out = results.parameters['layers_in_out'].reset_index()

        excluded_patterns = ['CO2_', 'MOB_', 'RES_']
        excluded_names = ['PAPER_MAKING_HR']
        excluded_flows = [
            'ACETIC_ACID', 'ACETONE', 'ALUMINUM', 'BENZENE', 'STEEL', 'CEMENT', 'ETHYLENE', 'TOLUENE', 'XYLENE',
            'PROPYLENE', 'PHENOL', 'ETHANE', 'ETHYLBENZENE', 'PE', 'FOOD', 'PAPER', 'PET', 'PP', 'PS', 'PVC',
            'STYRENE', 'STEEL',
        ]
        heat_pumps_technos = ['IND_HP_ELEC', 'DHN_HP_ELEC', 'DEC_HP_ELEC', 'DEC_THHP_GAS', 'DEC_THHP_BIOGAS']
        pattern = '|'.join(map(re.escape, excluded_patterns))

        energy_outputs = layers_in_out[
            (layers_in_out['layers_in_out'] > 0)
            & (~layers_in_out['index1'].str.contains(pattern))
            & (~layers_in_out['index1'].isin(excluded_flows))
            & (~layers_in_out['index0'].isin(excluded_names))
            ].groupby('index0').agg({'layers_in_out': 'sum', 'index1': list}).reset_index().rename(
            columns={'index0': 'Name', 'layers_in_out': 'energy output', 'index1': 'energy output flows'})

        energy_inputs = layers_in_out[
            (layers_in_out['layers_in_out'] < 0)
            & (~layers_in_out['index1'].str.contains(pattern))
            & (~layers_in_out['index1'].isin(excluded_flows))
            & (~layers_in_out['index0'].isin(excluded_names))
            ].groupby('index0').agg({'layers_in_out': 'sum', 'index1': list}).reset_index().rename(
            columns={'index0': 'Name', 'layers_in_out': 'energy input', 'index1': 'energy input flows'})

        energy_inputs_outputs = pd.merge(energy_inputs, energy_outputs, on='Name', how='right')
        energy_inputs_outputs['Losses'] = energy_inputs_outputs['energy input'] + energy_inputs_outputs['energy output']

        imbalanced_technos = energy_inputs_outputs[
            (energy_inputs_outputs['Losses'] > 0)
            & (~energy_inputs_outputs['Name'].isin(heat_pumps_technos))  # only HPs have a COP greater than 1
        ]['Name'].unique()

        imbalanced_technos_dict[year] = imbalanced_technos
        imbalanced_technos_list_all_years += list(imbalanced_technos)

    if len(imbalanced_technos_list_all_years) > 0:
        pytest.fail(f"Energy balance is not respected for the following technologies: {imbalanced_technos_dict}")