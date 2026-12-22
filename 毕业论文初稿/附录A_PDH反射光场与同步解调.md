# 附录 A　PDH 反射光场与同步解调

以下沿用第 1.4.1 节的腔反射系数和相位约定，推导反射信号中用于捕获和鉴频的两个分量。

设电光调制器（EOM）对入射光施加角频率为 $\Omega$、调制深度为 $\beta$ 的正弦相位调制，调制后的光场为

$$
E_{\mathrm{inc}} = E_{0}\exp\left[i\left(\omega t + \beta\sin\Omega t\right)\right]
\qquad\text{(A-1)}
$$

按 Jacobi–Anger 展开式，入射光场可写为

$$
E_{\mathrm{inc}} = E_{0}\sum_{n=-\infty}^{\infty} J_{n}(\beta)\exp\left[i(\omega + n\Omega)t\right]
\qquad\text{(A-2)}
$$

其中 $J_n$ 为第一类 $n$ 阶贝塞尔函数。调制深度较小、二阶及以上边带可忽略时，由 $J_{-1}(\beta) = -J_{1}(\beta)$ 得到载波与一对一阶边带的叠加形式

$$
E_{\mathrm{inc}} \approx E_{0}\left[J_{0}(\beta)e^{i\omega t} + J_{1}(\beta)e^{i(\omega+\Omega)t} - J_{1}(\beta)e^{i(\omega-\Omega)t}\right]
\qquad\text{(A-3)}
$$

两个一阶边带的振幅系数符号相反。将载波和边带分别乘以式（1.3）在相应频率处的复反射系数，可得反射光场

$$
\begin{aligned}
E_{\mathrm{ref}} \approx E_{0}\Bigl[&F(\omega)J_{0}(\beta)e^{i\omega t} \\
&{}+F(\omega+\Omega)J_{1}(\beta)e^{i(\omega+\Omega)t} \\
&{}-F(\omega-\Omega)J_{1}(\beta)e^{i(\omega-\Omega)t}\Bigr]
\end{aligned}
\qquad\text{(A-4)}
$$

光电探测器接收的反射光功率为 $P_{\mathrm{ref}} = |E_{\mathrm{ref}}|^{2}$。由式（A-4）可知，载波与两个边带拍频产生角频率为 $\Omega$ 的功率分量，两条边带相互拍频则产生角频率为 $2\Omega$ 的功率分量。记入射光功率为 $P_{0} = |E_{0}|^{2}$，将载波与边带的两项复振幅乘积合并为

$$
Q(\omega)=F(\omega)F^{\ast}(\omega+\Omega)-F^{\ast}(\omega)F(\omega-\Omega).
\qquad\text{(A-5)}
$$

低通滤波器的带宽远小于调制频率， $2\Omega$ 分量与参考信号混频后仍处于通带之外。保留直流分量和 $\Omega$ 分量，得到

$$
\begin{aligned}
\frac{P_{\mathrm{ref}}^{(0,\Omega)}}{P_0}
&=J_0^2(\beta)|F(\omega)|^2 \\
&\quad+J_1^2(\beta)\bigl(|F(\omega+\Omega)|^2+|F(\omega-\Omega)|^2\bigr) \\
&\quad+2J_0(\beta)J_1(\beta)\mathrm{Re}\thinspace Q(\omega)\cos(\Omega t) \\
&\quad+2J_0(\beta)J_1(\beta)\mathrm{Im}\thinspace Q(\omega)\sin(\Omega t).
\end{aligned}
\qquad\text{(A-6)}
$$

式（A-6）的前两项构成用于判定捕获条件的直流背景。将反射功率与 $\sin(\Omega t)$ 相乘并作周期平均时，仅最后一项有非零贡献，因 $\sin^2(\Omega t)$ 的周期平均值为 $1/2$，所得基带分量为 $P_0 J_0(\beta)J_1(\beta)\thinspace\mathrm{Im}\thinspace Q(\omega)$。按式（1.6）归一化即得 $\epsilon_{\mathrm{opt}}$。在这一近似下， $J_0(\beta)J_1(\beta)$ 在 $\beta\approx1.08$ 附近取极大值<sup>[16]</sup>。

若两侧边带均满足 $F(\omega\pm\Omega)\approx-1$，式（A-5）给出 $\mathrm{Im}\thinspace Q(\omega)\approx-2\thinspace\mathrm{Im}\thinspace F(\omega)$。代入式（1.7）的近共振展开，得到式（1.8）的鉴频斜率。解调参考存在相位偏差时，余弦分量也会进入基带，因而需要在实际解调相位下标定斜率。

对第 5.4.3 节的透射端，只需将式（A-5）中的三个反射系数分别换为对应频率处的复振幅透射系数。载波与两侧边带的拍频关系仍成立，式（1.7）所用的对称腔反射系数展开则仅适用于原模型。实际解调相位应根据透射端扫频结果选取。
