import json
import argparse
import zipfile
import xml.etree.ElementTree as ET
from collections import Counter, defaultdict
from pathlib import Path

parser = argparse.ArgumentParser(description='Build a note-event and interval graph from one MusicXML/MXL score.')
parser.add_argument('score', type=Path, help='Path to the downloaded MusicXML or compressed MXL score')
parser.add_argument('--out', type=Path, default=Path('data/menuet-note-network.json'), help='Output JSON path')
args = parser.parse_args()
src = args.score
with zipfile.ZipFile(src) as archive:
    xml_name = next(n for n in archive.namelist() if n.endswith('.xml') and not n.startswith('META-INF'))
    root = ET.fromstring(archive.read(xml_name))

def child_text(el, path, default=''):
    found = el.find(path)
    return found.text if found is not None and found.text is not None else default

parts_meta = {}
for part in root.findall('./part-list/score-part'):
    parts_meta[part.get('id')] = child_text(part, 'part-name', part.get('id'))

notes, measures = [], []
part_measure_notes = defaultdict(list)
note_counter = 0
for part in root.findall('./part'):
    pid, pname = part.get('id'), parts_meta.get(part.get('id'), part.get('id'))
    measure_start = 0.0
    for m_index, measure in enumerate(part.findall('measure')):
        number = measure.get('number', str(m_index + 1))
        divisions = float(child_text(measure, 'attributes/divisions', '8'))
        cursor = 0.0
        max_cursor = 0.0
        current_voice = '1'
        staff = '1'
        chord_onset = None
        for item in list(measure):
            tag = item.tag.rsplit('}', 1)[-1]
            if tag == 'attributes':
                div = child_text(item, 'divisions')
                if div:
                    divisions = float(div)
            elif tag == 'backup':
                cursor -= float(child_text(item, 'duration', '0')) / divisions
            elif tag == 'forward':
                cursor += float(child_text(item, 'duration', '0')) / divisions
                max_cursor = max(max_cursor, cursor)
            elif tag == 'note':
                dur = float(child_text(item, 'duration', '0')) / divisions
                voice = child_text(item, 'voice', '1')
                staff = child_text(item, 'staff', '1')
                pitch = item.find('pitch')
                if pitch is not None:
                    step = child_text(pitch, 'step')
                    octave = int(child_text(pitch, 'octave', '4'))
                    alter = int(float(child_text(pitch, 'alter', '0')))
                    accidental = { -2:'bb', -1:'b', 0:'', 1:'#', 2:'##' }.get(alter, '')
                    label = f'{step}{accidental}{octave}'
                    pc_base = {'C':0,'D':2,'E':4,'F':5,'G':7,'A':9,'B':11}[step]
                    midi = (octave + 1) * 12 + pc_base + alter
                    pitch_class = midi % 12
                    note_counter += 1
                    event = {
                        'id': f'n{note_counter}', 'part': pid, 'partName': pname,
                        'voice': voice, 'staff': staff, 'measure': number,
                        'measureIndex': m_index, 'beat': round(measure_start + cursor, 4),
                        'beatInMeasure': round(cursor, 4), 'duration': round(dur, 4),
                        'pitch': label, 'midi': midi, 'pitchClass': pitch_class,
                    'rest': False, 'grace': item.find('grace') is not None,
                    'tieStart': any(t.get('type') == 'start' for t in item.findall('tie')),
                        'tieStop': any(t.get('type') == 'stop' for t in item.findall('tie')),
                    }
                    notes.append(event)
                    part_measure_notes[(pid, number)].append(event)
                    max_cursor = max(max_cursor, cursor + dur)
                else:
                    max_cursor = max(max_cursor, cursor + dur)
                if item.find('chord') is None:
                    cursor += dur
        # Use the flute part's 3/4 meter map. Some keyboard measures in this
        # aggregated MusicXML have malformed cursor spans and must not redefine bars.
        ts = measure.find('attributes/time')
        beat_count = int(child_text(ts, 'beats', '3')) if ts is not None else 3
        beat_type = int(child_text(ts, 'beat-type', '4')) if ts is not None else 4
        measure_len = 1.0 if m_index == 0 else beat_count * 4 / beat_type
        if pid == 'P1':
            measures.append({'index': m_index, 'number': number, 'startBeat': round(measure_start,4), 'lengthBeats': round(measure_len,4)})
        measure_start += measure_len

# Ordered onset groups produce note-to-note arrows without arbitrary ordering inside a chord.
by_line = defaultdict(list)
for n in notes:
    by_line[(n['part'], n['voice'], n['staff'])].append(n)
edges, lines = [], []
interval_hist = Counter()
for (pid, voice, staff), line_notes in by_line.items():
    line_notes.sort(key=lambda n: (n['beat'], n['midi']))
    groups = []
    for n in line_notes:
        if not groups or abs(groups[-1]['beat'] - n['beat']) > 1e-5:
            groups.append({'beat': n['beat'], 'notes': []})
        groups[-1]['notes'].append(n)
    line_id = f'{pid}:{voice}:{staff}'
    for gi in range(len(groups)-1):
        a, b = groups[gi], groups[gi+1]
        for x in a['notes']:
            for y in b['notes']:
                delta = y['midi'] - x['midi']
                edges.append({'from': x['id'], 'to': y['id'], 'line': line_id, 'semitones': delta,
                              'absoluteSemitones': abs(delta), 'direction': 'up' if delta > 0 else ('down' if delta < 0 else 'same'),
                              'timeBeats': round(b['beat'] - a['beat'],4)})
                interval_hist[delta] += 1
    lines.append({'id': line_id, 'part': pid, 'partName': line_notes[0]['partName'], 'voice': voice, 'staff': staff,
                  'noteCount': len(line_notes), 'onsetGroups': len(groups)})

# Search melodic exact interval contours within each notated line.
motif_candidates = []
for line in lines:
    line_notes = [n for n in by_line[(line['part'], line['voice'], line['staff'])]]
    line_notes.sort(key=lambda n: (n['beat'], n['midi']))
    # Reduce simultaneous attacks to a single pitch only when the line truly has one note per onset.
    groups = []
    for n in line_notes:
        if not groups or groups[-1]['beat'] != n['beat']:
            groups.append({'beat': n['beat'], 'notes': []})
        groups[-1]['notes'].append(n)
    seq = [g['notes'][0] for g in groups if len(g['notes']) == 1 and not g['notes'][0]['grace']]
    for size in range(3, 8):
        seen = defaultdict(list)
        for i in range(len(seq)-size):
            interval = tuple(seq[j+1]['midi'] - seq[j]['midi'] for j in range(i,i+size))
            seen[interval].append(i)
        for interval, starts in seen.items():
            separated = [(i,j) for ix,i in enumerate(starts) for j in starts[ix+1:] if j-i >= size+2]
            if separated:
                motif_candidates.append({'line': line['id'], 'partName': line['partName'], 'intervals': list(interval),
                    'noteCount': size+1, 'occurrences': [{'fromIndex': i, 'measure': seq[i]['measure'], 'beat': seq[i]['beat'],
                    'startPitch': seq[i]['pitch'], 'endPitch': seq[i+size]['pitch']} for i in starts],
                    'distinctOccurrences': len(starts)})
motif_candidates.sort(key=lambda m:(-m['distinctOccurrences'],len(m['intervals']),m['line']))

pitch_counts = Counter(n['pitch'] for n in notes)
pc_names = ['C','C#','D','D#','E','F','F#','G','G#','A','A#','B']
pc_counts = Counter(n['pitchClass'] for n in notes)
part_counts = Counter(n['partName'] for n in notes)
stats = {
    'noteEvents': len(notes), 'parts': len(parts_meta), 'measures': len(measures),
    'beats': measures[-1]['startBeat'] + measures[-1]['lengthBeats'] if measures else 0,
    'uniquePitches': len(pitch_counts), 'pitchClassCounts': [{'pitchClass': pc_names[i], 'count': pc_counts[i]} for i in range(12)],
    'partNoteCounts': [{'part': k, 'count': v} for k,v in part_counts.items()],
    'intervalCounts': [{'semitones':k,'count':v} for k,v in sorted(interval_hist.items())],
    'intervalEdges': len(edges), 'exactMotifCandidates': len(motif_candidates),
    'topMotifs': motif_candidates[:35],
}
result = {
  'piece': 'Orchestral Suite No. 2 in B minor, BWV 1067 — Menuet (movement VII in this eight-section view)',
  'source': {'url':'https://scorebase.org/scores/30852','format':'compressed MusicXML (MXL)','scope':'34 measures; 8 notated parts; generic work title, section identification is inferred from meter, extent, and score content','accessed':'2026-12-12'},
  'interpretationNote':'The machine-readable score is a 34-measure section in 3/4 and is identified as the Menuet from its meter, extent, and score content. Suite-level movements are described in the analysis; note-event calculations here are restricted to this section.',
  'parts': [{'id':pid,'name':name} for pid,name in parts_meta.items()],
  'measures': measures, 'lines': lines, 'notes': notes, 'edges': edges,
  'stats': stats,
}
args.out.parent.mkdir(parents=True, exist_ok=True)
args.out.write_text(json.dumps(result,separators=(',',':')), encoding='utf-8')
print(json.dumps({'notes':len(notes),'edges':len(edges),'parts':len(parts_meta),'measures':len(measures),'lines':lines,'topMotifs':motif_candidates[:15],'pc':stats['pitchClassCounts'],'intervals':stats['intervalCounts']},indent=2))
