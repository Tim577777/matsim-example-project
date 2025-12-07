import pandas as pd

agents = pd.read_csv("./location/generated_agents_locations.csv")   # your generator output
sections_used = set(agents["origin_section_id"]).union(agents["dest_section_id"])

print("Number of unique sections selected:", len(sections_used))
print("Example IDs:", list(sections_used)[:20])



import xml.etree.ElementTree as ET

network_file = "./scenarios/paris_small/network.xml"
tree = ET.parse(network_file)
root = tree.getroot()

link_ids = set()

for link in root.find("links").findall("link"):
    link_ids.add(link.attrib["id"])

print("Number of links:", len(link_ids))
print("Example link IDs:", list(link_ids)[:20])


unmatched = sections_used - link_ids
print("Unmatched section IDs:", unmatched)

network_sections = {int(l.replace("link_", "")) for l in link_ids if l.startswith("link_")}

unmatched = sections_used - network_sections
print("Unmatched:", unmatched)