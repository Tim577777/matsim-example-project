import pandas as pd


# Check that link volumes exist
df = pd.read_csv("output/output_links.csv.gz", sep=";")
print(df.head())
print(df.columns)
print(df[['link', 'vol_bike']].head())  # adjust if columns differ
print("Total vol_bike:", df['vol_bike'].sum())

# Check mapping coverage
df_links = pd.read_csv("output/output_links.csv.gz", sep=";")
df_map   = pd.read_csv("network_section_mapping.csv")

link_ids_links = set(df_links['link'].astype(str))
link_ids_map   = set(df_map['link_id'].astype(str))

print("Links in link file:", len(link_ids_links))
print("Links in mapping:", len(link_ids_map))
print("Common links:", len(link_ids_links & link_ids_map))