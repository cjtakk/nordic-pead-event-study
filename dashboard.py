import streamlit as st
from Test_run import results

st.title('My First Quant Dashboard')
st.write('Here are the backtest results for my AI signals:')

# Show the table nicely
st.dataframe(results)

# Show a simple bar chart of 5-day returns
st.bar_chart(results.set_index('ticker')['excess_ret_5d'])