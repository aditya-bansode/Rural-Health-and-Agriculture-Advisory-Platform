document.getElementById("form").addEventListener("submit", function(e){
    e.preventDefault();

    fetch("/agriculture", {
        method: "POST",
        headers: {
            "Content-Type": "application/json"
        },
        body: JSON.stringify({
            soil: document.getElementById("soil").value,
            rainfall: parseInt(document.getElementById("rainfall").value),
            season: document.getElementById("season").value
        })
    })
    .then(res => res.json())
    .then(data => {
        document.getElementById("result").innerText =
            "Recommended Crop: " + data.recommended_crop;
    });
});