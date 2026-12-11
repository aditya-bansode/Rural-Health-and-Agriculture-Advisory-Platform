import json
import pandas as pd
from sklearn.tree import DecisionTreeClassifier
import pickle

df = pd.read_csv("crop_data.csv")

X = df[['N', 'P', 'K', 'temperature', 'humidity', 'ph', 'rainfall']]
y = df['label']

model = DecisionTreeClassifier()
model.fit(X, y)

pickle.dump(model, open("model.pkl", "wb"))

tree = model.tree_
exported_tree = {
    "classes": model.classes_.tolist(),
    "children_left": tree.children_left.tolist(),
    "children_right": tree.children_right.tolist(),
    "feature": tree.feature.tolist(),
    "threshold": tree.threshold.tolist(),
    "values": [v[0].tolist() for v in tree.value],
}
with open("model_tree.json", "w", encoding="utf-8") as f:
    json.dump(exported_tree, f)

print("Model trained and exported successfully!")