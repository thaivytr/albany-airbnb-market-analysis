import streamlit as st



#Configure the Streamlit application
st.set_page_config(
    page_title="Albany Airbnb Market Analysis",
    page_icon="🏠",
    layout="wide"  #to use the full page width
)

#Display the dashboard title
st.title("Albany Airbnb Market Analysis")

st.write("An interactive dashboard for exploring Airbnb rental prices, "
    "availability, neighbourhoods, and guest reviews in Albany, New York."
)

st.divider()

#Display a short project introduction
st.subheader("Project Overview")
st.markdown("""
This dashboard will explore the Albany Airbnb market through:

- **Pricing Analysis:** rental prices across room types and neighbourhoods.
- **Availability Analysis:** property availability patterns.
- **Guest Reviews:** ratings and historical review activity.
- **SQL Business Insights:** property comparisons and neighbourhood rankings.
""")

#Show the initial application status
st.info("Dashboard setup complete. Data integration will be added next.")