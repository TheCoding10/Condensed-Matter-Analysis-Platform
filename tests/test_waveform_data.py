"""Waveform scaling, peak preservation, malformed logs and bounded downloads."""
import base64
import hashlib
import json
from pathlib import Path
import struct
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import matplotlib.pyplot as plt
import numpy as np
from fastapi.testclient import TestClient

import api
import waveform_data as w


def synthetic_trace(order="<"):
    header = bytearray(346)
    header[:8] = b"WAVEDESC"
    header[16:26] = b"LECROY_2_3"
    def put(fmt, offset, value):
        struct.pack_into(order+fmt, header, offset, value)
    for fmt, offset, value in [('h',32,1),('h',34,1 if order=='<' else 0),('i',36,346),
                               ('i',60,6),('i',116,3),('i',128,2),('i',136,1),('i',144,1),
                               ('f',156,2),('f',160,3),('f',176,0.5),('d',180,-1)]:
        put(fmt,offset,value)
    header[196:197]=b'V';header[244:245]=b'S'
    return b'#9000000352'+header+np.array([-2,0,5],dtype=order+'i2').tobytes()


class WaveformTests(unittest.TestCase):
    def tearDown(self):
        plt.close('all')

    def test_endian_and_source_scaling_use_zero_based_sample_time(self):
        for order in ('<','>'):
            with self.subTest(order=order), TemporaryDirectory() as directory:
                raw=synthetic_trace(order)
                Path(directory,'source.trc').write_bytes(raw)
                header=w.trace_header(raw[:1024],len(raw))
                entry={'format':'trc','trace':header,'path':'source.trc','rows':3}
                page=w.table_page(directory,'unused',entry,0,3)
                np.testing.assert_array_equal(np.array(page)[:,1],[-1,-.5,0])
                np.testing.assert_array_equal(np.array(page)[:,2],[-7,-3,7])
                np.testing.assert_array_equal(np.array(page)[:,3],[-2,0,5])
                self.assertEqual(w.table_page(directory,'unused',entry,2,100)[0][0],2)
                with self.assertRaises(ValueError):w.trace_header(raw,len(raw)-1)

    def test_reduced_overview_keeps_narrow_peaks_and_order(self):
        values=np.zeros(20000);values[321]=100;values[9876]=-100
        chosen=w.extrema_indices(values,max_points=30)
        self.assertIn(321,chosen);self.assertIn(9876,chosen)
        self.assertLessEqual(len(chosen),30)
        self.assertTrue(np.all(np.diff(chosen)>0))
        self.assertEqual(chosen[0],0);self.assertEqual(chosen[-1],19999)

    def test_log_repairs_do_not_drop_rows_or_invent_values(self):
        columns,rows,warnings,original=w.parse_text(b'A\tB\tA\tB\n1\t2\n3\n','ambient')
        self.assertEqual(columns,['A','B'])
        self.assertEqual(rows,[[1,2],[3,None]])
        self.assertEqual(len(warnings),2)
        self.assertEqual(original,'A\tB\tA\tB')
        columns,rows,warnings,_=w.parse_text(b'1\t2\t3\n4\t5\t6\n','LeuvenLCR')
        self.assertEqual(columns,['Column_1','Column_2','Column_3'])
        self.assertEqual(rows[0],[1,2,3])
        self.assertTrue(warnings)
        columns,rows,_,_=w.parse_text(b'#Time\tField_file\n1\tdata/file\t\n','pulses')
        self.assertEqual(rows,[[1,'data/file']])

    def test_http_paging_plot_and_original_binary_download_are_exact(self):
        raw=synthetic_trace()
        with TemporaryDirectory() as directory:
            root=Path(directory);(root/'source.trc').write_bytes(raw)
            entry={'id':'example','format':'trc','trace':w.trace_header(raw,len(raw)),
                   'path':'source.trc','rows':3,'columns':['Sample','Time','Amplitude','Raw_ADC'],
                   'numeric_columns':['Sample','Time','Amplitude','Raw_ADC'],
                   'axis_labels':{'Time':'Time (s)','Amplitude':'Amplitude (V)'},
                   'bytes':len(raw),'sha256':hashlib.sha256(raw).hexdigest(),'preview_path':'preview.json'}
            rows=w.table_page(directory,'unused',entry,0,3)
            (root/'preview.json').write_text(json.dumps({'rows':rows}))
            alias={'path':directory,'remote_prefix':'unused'}
            headers={'X-App-Password':'waveform-test','X-Dataset':'pulsewaveforms'}
            with patch.object(api,'APP_PASSWORD','waveform-test'), \
                 patch.object(api,'_waveform_entry',return_value=(alias,entry)), \
                 patch.object(api,'INLINE_PLOTS',True), \
                 patch.object(api.cli,'PLOTS_DIR',root), TestClient(api.app) as client:
                self.assertEqual(client.get('/api/waveforms').status_code,401)
                page=client.get('/api/waveforms/example?offset=1&limit=1',headers=headers)
                self.assertEqual(page.json()['rows'],[[1,-.5,-3,0]])
                plot=client.get('/api/waveforms/example/plot?x=Time&y=Amplitude&start=1&stop=3',headers=headers)
                self.assertEqual(plot.status_code,200)
                self.assertEqual(plot.json()['source_points'],2)
                self.assertEqual(plot.json()['display_points'],2)
                self.assertTrue(plot.json()['url'].startswith('data:image/png;base64,'))
                self.assertEqual(client.get('/api/waveforms/example/plot?x=Field&y=Amplitude',headers=headers).status_code,400)
                first=client.get('/api/waveforms/example/source-chunk?offset=0&length=100',headers=headers).json()
                rest=client.get('/api/waveforms/example/source-chunk?offset=100',headers=headers).json()
                self.assertEqual(base64.b64decode(first['data'])+base64.b64decode(rest['data']),raw)
                self.assertEqual(client.get('/api/waveforms/example/source-chunk?offset=99999',headers=headers).status_code,416)


if __name__=='__main__':
    unittest.main()
